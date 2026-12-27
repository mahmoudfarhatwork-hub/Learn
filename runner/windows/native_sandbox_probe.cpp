#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include <userenv.h>
#include <aclapi.h>
#include <sddl.h>

#include <algorithm>
#include <atomic>
#include <cwchar>
#include <filesystem>
#include <iostream>
#include <mutex>
#include <sstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <thread>
#include <functional>
#include <utility>
#include <vector>

#pragma comment(lib, "userenv.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "ws2_32.lib")

namespace {
class Handle {
public:
    Handle() = default;
    explicit Handle(HANDLE value) : value_(value) {}
    ~Handle() { reset(); }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
    Handle(Handle&& other) noexcept : value_(other.release()) {}
    Handle& operator=(Handle&& other) noexcept {
        if (this != &other) reset(other.release());
        return *this;
    }
    HANDLE get() const { return value_; }
    explicit operator bool() const { return value_ != nullptr && value_ != INVALID_HANDLE_VALUE; }
    HANDLE release() { HANDLE value = value_; value_ = nullptr; return value; }
    void reset(HANDLE value = nullptr) {
        if (value_ != nullptr && value_ != INVALID_HANDLE_VALUE) CloseHandle(value_);
        value_ = value;
    }
private:
    HANDLE value_ = nullptr;
};

std::wstring QuoteArgument(const std::wstring& value) {
    std::wstring quoted = L"\"";
    size_t slashes = 0;
    for (wchar_t ch : value) {
        if (ch == L'\\') {
            ++slashes;
        } else if (ch == L'"') {
            quoted.append(slashes * 2 + 1, L'\\');
            quoted += L'"';
            slashes = 0;
        } else {
            quoted.append(slashes, L'\\');
            slashes = 0;
            quoted += ch;
        }
    }
    quoted.append(slashes * 2, L'\\');
    quoted += L'"';
    return quoted;
}

std::wstring MakeTempDirectory() {
    wchar_t tempPath[MAX_PATH + 1]{};
    const DWORD length = GetTempPathW(MAX_PATH, tempPath);
    if (length == 0 || length > MAX_PATH) throw std::runtime_error("GetTempPathW failed");
    wchar_t uniquePath[MAX_PATH + 1]{};
    if (!GetTempFileNameW(tempPath, L"NYX", 0, uniquePath))
        throw std::runtime_error("GetTempFileNameW failed");
    if (!DeleteFileW(uniquePath) || !CreateDirectoryW(uniquePath, nullptr))
        throw std::runtime_error("Could not create probe directory");
    return uniquePath;
}

void EnsureDirectory(const std::wstring& path) {
    if (!CreateDirectoryW(path.c_str(), nullptr) && GetLastError() != ERROR_ALREADY_EXISTS)
        throw std::runtime_error("Could not create sandbox workspace directory");
}

void GrantSidAccess(const std::wstring& path, PSID sid, DWORD permissions, bool inheritToChildren) {
    PACL oldDacl = nullptr;
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    DWORD status = GetNamedSecurityInfoW(
        const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
        nullptr, nullptr, &oldDacl, nullptr, &descriptor);
    if (status != ERROR_SUCCESS) throw std::runtime_error("GetNamedSecurityInfoW failed");

    EXPLICIT_ACCESSW access{};
    access.grfAccessPermissions = permissions;
    access.grfAccessMode = GRANT_ACCESS;
    access.grfInheritance = inheritToChildren
        ? (CONTAINER_INHERIT_ACE | OBJECT_INHERIT_ACE)
        : NO_INHERITANCE;
    BuildTrusteeWithSidW(&access.Trustee, sid);

    PACL newDacl = nullptr;
    status = SetEntriesInAclW(1, &access, oldDacl, &newDacl);
    if (status == ERROR_SUCCESS) {
        status = SetNamedSecurityInfoW(
            const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION, nullptr, nullptr, newDacl, nullptr);
    }
    if (newDacl) LocalFree(newDacl);
    if (descriptor) LocalFree(descriptor);
    if (status != ERROR_SUCCESS) throw std::runtime_error("Could not update access control list");
}

void GrantAppContainerReadExecute(const std::wstring& path, PSID appContainerSid,
                                  bool inheritToChildren) {
    GrantSidAccess(path, appContainerSid,
                   FILE_GENERIC_READ | FILE_GENERIC_EXECUTE, inheritToChildren);
}

void PrepareRuntimeRoot(const std::wstring& path) {
    DWORD attributes = GetFileAttributesW(path.c_str());
    if (attributes == INVALID_FILE_ATTRIBUTES) {
        if (!CreateDirectoryW(path.c_str(), nullptr))
            throw std::runtime_error("Could not create runtime staging directory");
        attributes = GetFileAttributesW(path.c_str());
    }
    if ((attributes & FILE_ATTRIBUTE_DIRECTORY) == 0)
        throw std::runtime_error("Runtime staging path is not a directory");

    PSID allPackagesSid = nullptr;
    if (!ConvertStringSidToSidW(L"S-1-15-2-1", &allPackagesSid))
        throw std::runtime_error("Could not resolve ALL APPLICATION PACKAGES SID");
    try {
        GrantSidAccess(path, allPackagesSid, FILE_GENERIC_READ | FILE_GENERIC_EXECUTE, true);
    } catch (...) {
        LocalFree(allPackagesSid);
        throw;
    }
    LocalFree(allPackagesSid);
    std::wcout << L"RUNTIME_ROOT_ACL=READY\n";
}

PSID CreateProbeProfile(const std::wstring& name) {
    PSID sid = nullptr;
    HRESULT hr = CreateAppContainerProfile(
        name.c_str(), L"NyxLearn sandbox probe",
        L"Temporary no-capability AppContainer used by automated tests",
        nullptr, 0, &sid);
    if (FAILED(hr)) {
        if (hr == HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS))
            hr = DeriveAppContainerSidFromAppContainerName(name.c_str(), &sid);
        if (FAILED(hr)) throw std::runtime_error("Create/derive AppContainer profile failed");
    }
    return sid;
}

void GrantWorkspaceAccess(const std::wstring& workspace, PSID appContainerSid) {
    GrantSidAccess(workspace, appContainerSid,
        FILE_GENERIC_READ | FILE_GENERIC_WRITE | FILE_GENERIC_EXECUTE | DELETE, true);
}

void GrantWorkspaceParentTraversal(const std::wstring& parent, PSID appContainerSid) {
    // Permit path traversal through the parent without granting directory listing or file reads.
    GrantSidAccess(parent, appContainerSid,
        FILE_TRAVERSE | FILE_READ_ATTRIBUTES | SYNCHRONIZE, false);
}

std::vector<wchar_t> BuildRestrictedEnvironment(
    const std::wstring& workspace,
    const std::wstring& runtimePath,
    const std::wstring& tccLibraryDirectory) {
    wchar_t windowsDirectory[MAX_PATH + 1]{};
    UINT windowsLength = GetWindowsDirectoryW(windowsDirectory, MAX_PATH);
    if (windowsLength == 0 || windowsLength >= MAX_PATH)
        throw std::runtime_error("GetWindowsDirectoryW failed");

    wchar_t systemDirectory[MAX_PATH + 1]{};
    UINT systemLength = GetSystemDirectoryW(systemDirectory, MAX_PATH);
    if (systemLength == 0 || systemLength >= MAX_PATH)
        throw std::runtime_error("GetSystemDirectoryW failed");

    const std::wstring temp = workspace + L"\\temp";
    const std::wstring appData = workspace + L"\\appdata";
    const std::wstring localAppData = workspace + L"\\localappdata";
    const std::wstring profile = workspace + L"\\profile";
    for (const auto& directory : { temp, appData, localAppData, profile })
        EnsureDirectory(directory);

    std::vector<std::pair<std::wstring, std::wstring>> variables = {
        { L"APPDATA", appData },
        { L"HOME", profile },
        { L"LOCALAPPDATA", localAppData },
        { L"PATH", runtimePath + L";" + systemDirectory },
        { L"SystemRoot", windowsDirectory },
        { L"TEMP", temp },
        { L"TMP", temp },
        { L"USERPROFILE", profile },
        { L"WINDIR", windowsDirectory },
    };
    if (!tccLibraryDirectory.empty())
        variables.emplace_back(L"TCCDIR", tccLibraryDirectory);
    std::sort(variables.begin(), variables.end(), [](const auto& left, const auto& right) {
        return _wcsicmp(left.first.c_str(), right.first.c_str()) < 0;
    });

    std::vector<wchar_t> block;
    for (const auto& item : variables) {
        block.insert(block.end(), item.first.begin(), item.first.end());
        block.push_back(L'=');
        block.insert(block.end(), item.second.begin(), item.second.end());
        block.push_back(L'\0');
    }
    block.push_back(L'\0');
    return block;
}

void WriteTextFile(const std::wstring& path, const std::string& contents) {
    Handle file(CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr,
        CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr));
    if (!file) throw std::runtime_error("Could not create sandbox test source file");
    DWORD written = 0;
    if (!WriteFile(file.get(), contents.data(), static_cast<DWORD>(contents.size()),
                   &written, nullptr) || written != static_cast<DWORD>(contents.size()))
        throw std::runtime_error("Could not write sandbox test source file");
}


std::string ReadTextFile(const std::wstring& path) {
    Handle file(CreateFileW(path.c_str(), GENERIC_READ,
        FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL, nullptr));
    if (!file) return {};
    LARGE_INTEGER size{};
    if (!GetFileSizeEx(file.get(), &size) || size.QuadPart < 0 || size.QuadPart > 32768)
        return {};
    std::string contents(static_cast<size_t>(size.QuadPart), '\0');
    DWORD read = 0;
    if (!contents.empty() && (!ReadFile(file.get(), contents.data(),
            static_cast<DWORD>(contents.size()), &read, nullptr) ||
            read != static_cast<DWORD>(contents.size()))) return {};
    return contents;
}


int RunCapturedProcess(const std::wstring& resultPath,
    const std::wstring& executable,
    const std::vector<std::wstring>& arguments,
    DWORD timeoutMs) {
    HANDLE token = nullptr;
    DWORD appContainerValue = 0;
    DWORD tokenInformationBytes = 0;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token))
        throw std::runtime_error("Capture wrapper could not query its process token");
    const BOOL tokenRead = GetTokenInformation(token, TokenIsAppContainer,
        &appContainerValue, sizeof(appContainerValue), &tokenInformationBytes);
    const DWORD tokenError = tokenRead ? ERROR_SUCCESS : GetLastError();
    CloseHandle(token);
    if (!tokenRead || appContainerValue == 0) {
        WriteTextFile(resultPath, "Capture wrapper is not running as an AppContainer. TOKEN_ERROR=" +
            std::to_string(tokenError));
        return 1;
    }

    SECURITY_ATTRIBUTES inheritable{};
    inheritable.nLength = sizeof(inheritable);
    inheritable.bInheritHandle = TRUE;

    Handle logFile(CreateFileW(resultPath.c_str(), GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE, &inheritable, CREATE_ALWAYS,
        FILE_ATTRIBUTE_NORMAL, nullptr));
    if (!logFile) {
        const DWORD error = GetLastError();
        throw std::runtime_error("Could not create compiler diagnostic log: " + std::to_string(error));
    }

    HANDLE inputReadRaw = nullptr;
    HANDLE inputWriteRaw = nullptr;
    if (!CreatePipe(&inputReadRaw, &inputWriteRaw, &inheritable, 0))
        throw std::runtime_error("Could not create compiler stdin pipe: " +
            std::to_string(GetLastError()));
    Handle inputRead(inputReadRaw);
    Handle inputWrite(inputWriteRaw);
    if (!SetHandleInformation(inputWrite.get(), HANDLE_FLAG_INHERIT, 0))
        throw std::runtime_error("Could not protect compiler stdin pipe writer: " +
            std::to_string(GetLastError()));

    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = inputRead.get();
    startup.hStdOutput = logFile.get();
    startup.hStdError = logFile.get();

    std::wstring commandLine = QuoteArgument(executable);
    for (const auto& argument : arguments) {
        commandLine += L" ";
        commandLine += QuoteArgument(argument);
    }
    std::vector<wchar_t> mutableCommand(commandLine.begin(), commandLine.end());
    mutableCommand.push_back(L'\0');

    PROCESS_INFORMATION processInfo{};
    const BOOL created = CreateProcessW(
        executable.c_str(), mutableCommand.data(), nullptr, nullptr, TRUE,
        CREATE_NO_WINDOW, nullptr, nullptr, &startup, &processInfo);
    const DWORD createError = created ? ERROR_SUCCESS : GetLastError();
    logFile.reset();
    inputRead.reset();
    inputWrite.reset(); // EOF is delivered to the compiler as soon as it starts.

    if (!created) {
        WriteTextFile(resultPath, "CreateProcessW for compiler failed: " + std::to_string(createError));
        return 1;
    }

    Handle process(processInfo.hProcess);
    Handle thread(processInfo.hThread);
    const DWORD wait = WaitForSingleObject(process.get(), timeoutMs);
    bool timedOut = false;
    if (wait == WAIT_TIMEOUT) {
        timedOut = true;
        TerminateProcess(process.get(), ERROR_TIMEOUT);
        WaitForSingleObject(process.get(), 3000);
    } else if (wait != WAIT_OBJECT_0) {
        const DWORD error = GetLastError();
        TerminateProcess(process.get(), ERROR_PROCESS_ABORTED);
        WaitForSingleObject(process.get(), 3000);
        throw std::runtime_error("Could not wait for compiler process: " + std::to_string(error));
    }

    DWORD exitCode = STILL_ACTIVE;
    if (!GetExitCodeProcess(process.get(), &exitCode))
        throw std::runtime_error("Could not read compiler process exit code");

    std::string diagnostics = ReadTextFile(resultPath);
    diagnostics += "\nWRAPPED_PROCESS_EXIT_CODE=" + std::to_string(exitCode);
    diagnostics += "\nWRAPPED_PROCESS_TIMED_OUT=" + std::string(timedOut ? "1" : "0");
    WriteTextFile(resultPath, diagnostics);
    return (!timedOut && exitCode == 0) ? 0 : 1;
}



int RunUserProcess(const std::wstring& stdoutPath,
    const std::wstring& stderrPath,
    const std::wstring& statusPath,
    const std::wstring& executable,
    const std::vector<std::wstring>& arguments,
    DWORD timeoutMs) {
    HANDLE currentToken = nullptr;
    DWORD appContainerValue = 0;
    DWORD tokenBytes = 0;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &currentToken)) {
        const DWORD error = GetLastError();
        WriteTextFile(statusPath, "SPAWN_ERROR=" + std::to_string(error) + "\n");
        return 1;
    }
    const BOOL tokenRead = GetTokenInformation(currentToken, TokenIsAppContainer,
        &appContainerValue, sizeof(appContainerValue), &tokenBytes);
    const DWORD tokenError = tokenRead ? ERROR_SUCCESS : GetLastError();
    CloseHandle(currentToken);
    if (!tokenRead || appContainerValue == 0) {
        WriteTextFile(statusPath, "SPAWN_ERROR=" +
            std::to_string(tokenRead ? ERROR_ACCESS_DENIED : tokenError) + "\n");
        return 1;
    }

    SECURITY_ATTRIBUTES inheritable{};
    inheritable.nLength = sizeof(inheritable);
    inheritable.bInheritHandle = TRUE;

    HANDLE stdoutReadRaw = nullptr, stdoutWriteRaw = nullptr;
    HANDLE stderrReadRaw = nullptr, stderrWriteRaw = nullptr;
    HANDLE stdinReadRaw = nullptr, stdinWriteRaw = nullptr;
    auto closeRaw = [](HANDLE& value) {
        if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value);
        value = nullptr;
    };

    if (!CreatePipe(&stdoutReadRaw, &stdoutWriteRaw, &inheritable, 0) ||
        !CreatePipe(&stderrReadRaw, &stderrWriteRaw, &inheritable, 0) ||
        !CreatePipe(&stdinReadRaw, &stdinWriteRaw, &inheritable, 0)) {
        const DWORD error = GetLastError();
        closeRaw(stdoutReadRaw); closeRaw(stdoutWriteRaw);
        closeRaw(stderrReadRaw); closeRaw(stderrWriteRaw);
        closeRaw(stdinReadRaw); closeRaw(stdinWriteRaw);
        WriteTextFile(statusPath, "SPAWN_ERROR=" + std::to_string(error) + "\n");
        return 1;
    }

    Handle stdoutRead(stdoutReadRaw), stdoutWrite(stdoutWriteRaw);
    Handle stderrRead(stderrReadRaw), stderrWrite(stderrWriteRaw);
    Handle stdinRead(stdinReadRaw), stdinWrite(stdinWriteRaw);

    if (!SetHandleInformation(stdoutRead.get(), HANDLE_FLAG_INHERIT, 0) ||
        !SetHandleInformation(stderrRead.get(), HANDLE_FLAG_INHERIT, 0) ||
        !SetHandleInformation(stdinWrite.get(), HANDLE_FLAG_INHERIT, 0)) {
        const DWORD error = GetLastError();
        WriteTextFile(statusPath, "SPAWN_ERROR=" + std::to_string(error) + "\n");
        return 1;
    }

    SIZE_T attributeBytes = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &attributeBytes);
    std::vector<unsigned char> attributeStorage(attributeBytes);
    auto* attributes = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributeStorage.data());
    if (!InitializeProcThreadAttributeList(attributes, 1, 0, &attributeBytes)) {
        const DWORD error = GetLastError();
        WriteTextFile(statusPath, "SPAWN_ERROR=" + std::to_string(error) + "\n");
        return 1;
    }

    HANDLE inheritedHandles[] = { stdinRead.get(), stdoutWrite.get(), stderrWrite.get() };
    if (!UpdateProcThreadAttribute(attributes, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
            inheritedHandles, sizeof(inheritedHandles), nullptr, nullptr)) {
        const DWORD error = GetLastError();
        DeleteProcThreadAttributeList(attributes);
        WriteTextFile(statusPath, "SPAWN_ERROR=" + std::to_string(error) + "\n");
        return 1;
    }

    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = stdinRead.get();
    startup.StartupInfo.hStdOutput = stdoutWrite.get();
    startup.StartupInfo.hStdError = stderrWrite.get();
    startup.lpAttributeList = attributes;

    std::wstring commandLine = QuoteArgument(executable);
    for (const auto& argument : arguments) {
        commandLine += L" ";
        commandLine += QuoteArgument(argument);
    }
    std::vector<wchar_t> mutableCommand(commandLine.begin(), commandLine.end());
    mutableCommand.push_back(L'\0');

    PROCESS_INFORMATION processInfo{};
    const ULONGLONG started = GetTickCount64();
    const BOOL created = CreateProcessW(
        executable.c_str(), mutableCommand.data(), nullptr, nullptr, TRUE,
        EXTENDED_STARTUPINFO_PRESENT | CREATE_NO_WINDOW,
        nullptr, nullptr, reinterpret_cast<LPSTARTUPINFOW>(&startup), &processInfo);
    const DWORD createError = created ? ERROR_SUCCESS : GetLastError();
    DeleteProcThreadAttributeList(attributes);

    stdinRead.reset();
    stdoutWrite.reset();
    stderrWrite.reset();
    stdinWrite.reset(); // The learner process receives EOF immediately.

    if (!created) {
        WriteTextFile(statusPath, "SPAWN_ERROR=" + std::to_string(createError) + "\n");
        return 1;
    }

    Handle process(processInfo.hProcess);
    Handle thread(processInfo.hThread);
    std::string stdoutText;
    std::string stderrText;
    std::mutex outputMutex;
    std::atomic<size_t> capturedBytes{0};
    std::atomic<bool> outputTruncated{false};

    auto drainPipe = [&](HANDLE pipe, std::string& destination) {
        char buffer[2048];
        DWORD bytesRead = 0;
        while (ReadFile(pipe, buffer, sizeof(buffer), &bytesRead, nullptr) && bytesRead > 0) {
            const size_t previous = capturedBytes.fetch_add(static_cast<size_t>(bytesRead));
            const size_t remaining = previous < 20000 ? 20000 - previous : 0;
            const size_t keep = std::min<size_t>(remaining, static_cast<size_t>(bytesRead));
            if (keep < static_cast<size_t>(bytesRead))
                outputTruncated.store(true);
            if (keep > 0) {
                std::lock_guard<std::mutex> lock(outputMutex);
                destination.append(buffer, keep);
            }
        }
    };

    std::thread stdoutReader(drainPipe, stdoutRead.get(), std::ref(stdoutText));
    std::thread stderrReader(drainPipe, stderrRead.get(), std::ref(stderrText));

    const DWORD wait = WaitForSingleObject(process.get(), timeoutMs);
    bool timedOut = false;
    DWORD exitCode = STILL_ACTIVE;
    if (wait == WAIT_TIMEOUT) {
        timedOut = true;
        TerminateProcess(process.get(), ERROR_TIMEOUT);
        WaitForSingleObject(process.get(), 2000);
    } else if (wait != WAIT_OBJECT_0) {
        const DWORD error = GetLastError();
        TerminateProcess(process.get(), ERROR_PROCESS_ABORTED);
        WaitForSingleObject(process.get(), 2000);
        CancelSynchronousIo(stdoutReader.native_handle());
        CancelSynchronousIo(stderrReader.native_handle());
        stdoutReader.join();
        stderrReader.join();
        throw std::runtime_error("Could not wait for learner process: " + std::to_string(error));
    }

    if (!GetExitCodeProcess(process.get(), &exitCode))
        exitCode = ERROR_PROCESS_ABORTED;

    // A learner may leave descendants holding pipe handles. Cancel pending reads;
    // the parent Job Object closes the whole process tree immediately after this wrapper exits.
    CancelSynchronousIo(stdoutReader.native_handle());
    CancelSynchronousIo(stderrReader.native_handle());
    stdoutReader.join();
    stderrReader.join();

    const ULONGLONG elapsed = GetTickCount64() - started;
    WriteTextFile(stdoutPath, stdoutText);
    WriteTextFile(stderrPath, stderrText);

    std::string status =
        "EXIT_CODE=" + std::to_string(exitCode) + "\n" +
        "TIMED_OUT=" + std::string(timedOut ? "1" : "0") + "\n" +
        "OUTPUT_TRUNCATED=" + std::string(outputTruncated.load() ? "1" : "0") + "\n" +
        "DURATION_MS=" + std::to_string(elapsed) + "\n";
    WriteTextFile(statusPath, status);
    return 0;
}

std::string JsonEscape(const std::string& value) {
    std::string result;
    result.reserve(value.size() + 16);
    const char hex[] = "0123456789abcdef";
    for (unsigned char ch : value) {
        switch (ch) {
        case '"': result += "\\\""; break;
        case '\\': result += "\\\\"; break;
        case '\b': result += "\\b"; break;
        case '\f': result += "\\f"; break;
        case '\n': result += "\\n"; break;
        case '\r': result += "\\r"; break;
        case '\t': result += "\\t"; break;
        default:
            if (ch < 0x20) {
                result += "\\u00";
                result += hex[(ch >> 4) & 0x0f];
                result += hex[ch & 0x0f];
            } else {
                result += static_cast<char>(ch);
            }
        }
    }
    return result;
}

long long StatusValue(const std::string& status, const std::string& key, long long fallback) {
    const std::string marker = key + "=";
    const size_t position = status.find(marker);
    if (position == std::string::npos) return fallback;
    const size_t start = position + marker.size();
    const size_t end = status.find_first_of("\r\n", start);
    try {
        return std::stoll(status.substr(start, end == std::string::npos ? end : end - start));
    } catch (...) {
        return fallback;
    }
}

void PrintRunJson(bool ok, bool timedOut, long long exitCode,
    const std::string& stdoutText, const std::string& stderrText,
    long long durationMs, bool outputTruncated) {
    std::cout << "{\"ok\":" << (ok ? "true" : "false")
        << ",\"timed_out\":" << (timedOut ? "true" : "false")
        << ",\"exit_code\":";
    if (timedOut) std::cout << "null";
    else std::cout << exitCode;
    std::cout << ",\"stdout\":\"" << JsonEscape(stdoutText)
        << "\",\"stderr\":\"" << JsonEscape(stderrText)
        << "\",\"duration_ms\":" << durationMs
        << ",\"output_truncated\":" << (outputTruncated ? "true" : "false")
        << "}\n";
}

std::string ReadCodeFile(const std::wstring& path) {
    Handle file(CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ,
        nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr));
    if (!file) throw std::runtime_error("Could not open submitted code file: " + std::to_string(GetLastError()));
    LARGE_INTEGER size{};
    if (!GetFileSizeEx(file.get(), &size) || size.QuadPart <= 0 || size.QuadPart > 32 * 1024)
        throw std::runtime_error("Submitted code must be between 1 and 32768 bytes.");
    std::string code(static_cast<size_t>(size.QuadPart), '\0');
    DWORD bytesRead = 0;
    if (!ReadFile(file.get(), code.data(), static_cast<DWORD>(code.size()),
                  &bytesRead, nullptr) || bytesRead != static_cast<DWORD>(code.size()))
        throw std::runtime_error("Could not read submitted code file.");
    return code;
}

void ConfigureJob(HANDLE job, bool compilerMode = false) {
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags =
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE |
        JOB_OBJECT_LIMIT_ACTIVE_PROCESS |
        JOB_OBJECT_LIMIT_PROCESS_MEMORY |
        JOB_OBJECT_LIMIT_JOB_MEMORY;
    limits.BasicLimitInformation.ActiveProcessLimit = compilerMode ? 64 : 32;
    limits.ProcessMemoryLimit = compilerMode
        ? 1536ull * 1024ull * 1024ull : 256ull * 1024ull * 1024ull;
    limits.JobMemoryLimit = compilerMode
        ? 3072ull * 1024ull * 1024ull : 512ull * 1024ull * 1024ull;
    if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits)))
        throw std::runtime_error("Could not set Job Object memory/process limits");

    JOBOBJECT_CPU_RATE_CONTROL_INFORMATION cpu{};
    cpu.ControlFlags = JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP;
    cpu.CpuRate = compilerMode ? 7500 : 5000;
    if (!SetInformationJobObject(job, JobObjectCpuRateControlInformation, &cpu, sizeof(cpu)))
        throw std::runtime_error("Could not set Job Object CPU limit");
}

struct LaunchedProcess {
    Handle process;
    Handle thread;
};

LaunchedProcess StartAppContainerProcess(
    const std::wstring& executable,
    const std::vector<std::wstring>& arguments,
    const std::wstring& workingDirectory,
    const std::wstring& runtimePath,
    const std::wstring& tccLibraryDirectory,
    PSID appContainerSid,
    HANDLE job) {
    SIZE_T attributeBytes = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &attributeBytes);
    std::vector<unsigned char> attributeStorage(attributeBytes);
    auto* attributes = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributeStorage.data());
    if (!InitializeProcThreadAttributeList(attributes, 1, 0, &attributeBytes))
        throw std::runtime_error("InitializeProcThreadAttributeList failed");

    SECURITY_CAPABILITIES capabilities{};
    capabilities.AppContainerSid = appContainerSid;
    capabilities.CapabilityCount = 0;
    capabilities.Capabilities = nullptr;
    capabilities.Reserved = 0;
    if (!UpdateProcThreadAttribute(attributes, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
            &capabilities, sizeof(capabilities), nullptr, nullptr)) {
        const DWORD error = GetLastError();
        DeleteProcThreadAttributeList(attributes);
        throw std::runtime_error("UpdateProcThreadAttribute SECURITY_CAPABILITIES failed: " +
            std::to_string(error));
    }

    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.lpAttributeList = attributes;

    std::wstring commandLine = QuoteArgument(executable);
    for (const auto& argument : arguments) {
        commandLine += L" ";
        commandLine += QuoteArgument(argument);
    }
    std::vector<wchar_t> mutableCommand(commandLine.begin(), commandLine.end());
    mutableCommand.push_back(L'\0');
    auto environment = BuildRestrictedEnvironment(
        workingDirectory, runtimePath, tccLibraryDirectory);

    PROCESS_INFORMATION processInfo{};
    const BOOL created = CreateProcessW(
        executable.c_str(), mutableCommand.data(), nullptr, nullptr, FALSE,
        EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_NO_WINDOW |
            CREATE_UNICODE_ENVIRONMENT,
        environment.data(), workingDirectory.c_str(),
        reinterpret_cast<LPSTARTUPINFOW>(&startup), &processInfo);
    const DWORD createError = created ? ERROR_SUCCESS : GetLastError();
    DeleteProcThreadAttributeList(attributes);
    if (!created) {
        throw std::runtime_error("CreateProcessW in AppContainer failed: " +
            std::to_string(createError));
    }

    Handle process(processInfo.hProcess);
    Handle thread(processInfo.hThread);
    if (!AssignProcessToJobObject(job, process.get())) {
        const DWORD error = GetLastError();
        TerminateProcess(process.get(), ERROR_ACCESS_DENIED);
        WaitForSingleObject(process.get(), 2000);
        throw std::runtime_error("AssignProcessToJobObject failed: " + std::to_string(error));
    }
    if (ResumeThread(thread.get()) == static_cast<DWORD>(-1)) {
        const DWORD error = GetLastError();
        TerminateJobObject(job, ERROR_PROCESS_ABORTED);
        throw std::runtime_error("ResumeThread failed: " + std::to_string(error));
    }
    return { std::move(process), std::move(thread) };
}

struct RunResult {
    DWORD exitCode = STILL_ACTIVE;
    bool timedOut = false;
    std::string output;
};

RunResult WaitAndCollect(LaunchedProcess& launched, HANDLE job, DWORD timeoutMs) {
    RunResult result;
    const DWORD wait = WaitForSingleObject(launched.process.get(), timeoutMs);
    if (wait == WAIT_TIMEOUT) {
        result.timedOut = true;
        TerminateJobObject(job, ERROR_TIMEOUT);
        WaitForSingleObject(launched.process.get(), 3000);
    } else if (wait != WAIT_OBJECT_0) {
        TerminateJobObject(job, ERROR_PROCESS_ABORTED);
    }
    // Kill any detached descendants that remain in the job when the leader exits.
    TerminateJobObject(job, ERROR_PROCESS_ABORTED);
    if (!GetExitCodeProcess(launched.process.get(), &result.exitCode))
        throw std::runtime_error("GetExitCodeProcess failed");
    return result;
}

std::wstring ParentDirectory(const std::wstring& executable);
std::wstring JoinPath(const std::wstring& left, const std::wstring& right);

int RunOneProgram(const std::wstring& language, const std::wstring& codePath,
    const std::wstring& pythonExe, const std::wstring& nodeExe,
    const std::wstring& tccExe, const std::wstring& tccLibraryDirectory) {
    const ULONGLONG overallStarted = GetTickCount64();
    std::wstring root;
    std::wstring profileName;
    PSID appContainerSid = nullptr;
    bool profileCreated = false;

    try {
        if (language != L"python" && language != L"javascript" && language != L"c")
            throw std::runtime_error("Unsupported language. Use python, javascript, or c.");

        const std::string sourceCode = ReadCodeFile(codePath);
        root = MakeTempDirectory();
        const std::wstring inputDirectory = root + L"\\input";
        const std::wstring workDirectory = root + L"\\work";
        EnsureDirectory(inputDirectory);
        EnsureDirectory(workDirectory);

        std::wstring sourcePath;
        std::wstring targetExecutable;
        std::vector<std::wstring> targetArguments;
        if (language == L"python") {
            sourcePath = inputDirectory + L"\\main.py";
            targetExecutable = pythonExe;
            targetArguments = { L"-I", L"-B", sourcePath };
        } else if (language == L"javascript") {
            sourcePath = inputDirectory + L"\\main.js";
            targetExecutable = nodeExe;
            targetArguments = { L"--disable-proto=throw", sourcePath };
        } else {
            sourcePath = inputDirectory + L"\\main.c";
            targetExecutable = tccExe;
            targetArguments = { L"-B", tccLibraryDirectory, L"-run", sourcePath };
        }
        WriteTextFile(sourcePath, sourceCode);

        const std::wstring pythonDirectory = ParentDirectory(pythonExe);
        const std::wstring nodeDirectory = ParentDirectory(nodeExe);
        const std::wstring tccDirectory = ParentDirectory(tccExe);
        wchar_t systemPath[MAX_PATH + 1]{};
        const UINT systemPathLength = GetSystemDirectoryW(systemPath, MAX_PATH);
        if (systemPathLength == 0 || systemPathLength >= MAX_PATH)
            throw std::runtime_error("Could not query Windows system directory.");
        const std::wstring systemDirectory(systemPath, systemPathLength);
        const std::wstring runtimePath = JoinPath(
            JoinPath(JoinPath(pythonDirectory, nodeDirectory), tccDirectory), systemDirectory);

        profileName = L"NyxLearnRun-" +
            std::to_wstring(GetCurrentProcessId()) + L"-" + std::to_wstring(GetTickCount64());
        appContainerSid = CreateProbeProfile(profileName);
        profileCreated = true;

        GrantWorkspaceParentTraversal(root, appContainerSid);
        GrantAppContainerReadExecute(inputDirectory, appContainerSid, true);
        GrantAppContainerReadExecute(sourcePath, appContainerSid, false);
        GrantWorkspaceAccess(workDirectory, appContainerSid);
        GrantAppContainerReadExecute(pythonDirectory, appContainerSid, true);
        GrantAppContainerReadExecute(nodeDirectory, appContainerSid, true);
        GrantAppContainerReadExecute(tccDirectory, appContainerSid, true);

        const std::wstring wrapperPath = workDirectory + L"\\nyxlearn-run-wrapper.exe";
        wchar_t currentExecutable[MAX_PATH + 1]{};
        const DWORD currentLength = GetModuleFileNameW(nullptr, currentExecutable, MAX_PATH);
        if (currentLength == 0 || currentLength >= MAX_PATH ||
            !CopyFileW(currentExecutable, wrapperPath.c_str(), FALSE))
            throw std::runtime_error("Could not stage native sandbox wrapper.");

        const std::wstring stdoutPath = workDirectory + L"\\stdout.txt";
        const std::wstring stderrPath = workDirectory + L"\\stderr.txt";
        const std::wstring statusPath = workDirectory + L"\\status.txt";
        Handle job(CreateJobObjectW(nullptr, nullptr));
        if (!job) throw std::runtime_error("Could not create learner Job Object.");
        ConfigureJob(job.get(), false);

        std::vector<std::wstring> wrapperArguments = {
            L"--capture-run", stdoutPath, stderrPath, statusPath, targetExecutable
        };
        wrapperArguments.insert(wrapperArguments.end(), targetArguments.begin(), targetArguments.end());

        auto launched = StartAppContainerProcess(
            wrapperPath, wrapperArguments, workDirectory, runtimePath,
            tccLibraryDirectory, appContainerSid, job.get());

        auto waitResult = WaitAndCollect(launched, job.get(), 8500);
        const std::string status = ReadTextFile(statusPath);
        const std::string stdoutText = ReadTextFile(stdoutPath);
        const std::string stderrText = ReadTextFile(stderrPath);

        const long long spawnError = StatusValue(status, "SPAWN_ERROR", 0);
        const bool timedOut = waitResult.timedOut ||
            StatusValue(status, "TIMED_OUT", 0) != 0;
        const long long exitCode = StatusValue(status, "EXIT_CODE",
            spawnError != 0 ? spawnError : waitResult.exitCode);
        std::string effectiveStderr = stderrText;
        if (spawnError != 0)
            effectiveStderr += "Could not start the packaged runtime. Win32 error: " +
                std::to_string(spawnError);
        const long long duration = static_cast<long long>(GetTickCount64() - overallStarted);
        const bool truncated = StatusValue(status, "OUTPUT_TRUNCATED", 0) != 0;
        const bool ok = !timedOut && exitCode == 0 && waitResult.exitCode == 0;

        PrintRunJson(ok, timedOut, exitCode, stdoutText, effectiveStderr, duration, truncated);

        DeleteAppContainerProfile(profileName.c_str());
        profileCreated = false;
        FreeSid(appContainerSid);
        appContainerSid = nullptr;

        std::error_code cleanupError;
        std::filesystem::remove_all(root, cleanupError);
        if (cleanupError)
            std::cerr << "Warning: temporary sandbox workspace cleanup failed.\n";
        return 0;
    } catch (const std::exception& error) {
        if (profileCreated && !profileName.empty())
            DeleteAppContainerProfile(profileName.c_str());
        if (appContainerSid)
            FreeSid(appContainerSid);
        if (!root.empty()) {
            std::error_code cleanupError;
            std::filesystem::remove_all(root, cleanupError);
        }
        PrintRunJson(false, false, -1, "", error.what(),
            static_cast<long long>(GetTickCount64() - overallStarted), false);
        return 0;
    }
}


bool ParentLoopbackControlConnects(unsigned short port) {
    SOCKET control = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (control == INVALID_SOCKET) return false;
    sockaddr_in target{};
    target.sin_family = AF_INET;
    target.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    target.sin_port = htons(port);
    const bool connected = connect(control, reinterpret_cast<sockaddr*>(&target),
                                   static_cast<int>(sizeof(target))) == 0;
    closesocket(control);
    return connected;
}

SOCKET StartLoopbackListener(unsigned short& port) {
    SOCKET listener = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (listener == INVALID_SOCKET) throw std::runtime_error("socket() failed");
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = 0;
    if (bind(listener, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == SOCKET_ERROR ||
        listen(listener, 1) == SOCKET_ERROR) {
        closesocket(listener);
        throw std::runtime_error("Could not create loopback test listener");
    }
    int addressLength = static_cast<int>(sizeof(address));
    if (getsockname(listener, reinterpret_cast<sockaddr*>(&address), &addressLength) == SOCKET_ERROR) {
        closesocket(listener);
        throw std::runtime_error("getsockname failed");
    }
    port = ntohs(address.sin_port);
    return listener;
}

int ChildProbe(const wchar_t* sentinelPath, unsigned short port, const std::wstring& resultPath) {
    HANDLE token = nullptr;
    DWORD isAppContainerValue = 0;
    DWORD tokenIsAppContainerError = ERROR_SUCCESS;
    DWORD tokenIsAppContainerBytes = 0;
    bool appContainerSidPresent = false;
    if (OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) {
        if (!GetTokenInformation(token, TokenIsAppContainer, &isAppContainerValue,
                                 sizeof(isAppContainerValue), &tokenIsAppContainerBytes)) {
            tokenIsAppContainerError = GetLastError();
        }
        DWORD requiredBytes = 0;
        GetTokenInformation(token, TokenAppContainerSid, nullptr, 0, &requiredBytes);
        if (requiredBytes > 0 && requiredBytes <= 4096) {
            std::vector<unsigned char> sidBuffer(requiredBytes);
            if (GetTokenInformation(token, TokenAppContainerSid, sidBuffer.data(),
                                    requiredBytes, &requiredBytes)) {
                auto* tokenSid = reinterpret_cast<TOKEN_APPCONTAINER_INFORMATION*>(sidBuffer.data());
                appContainerSidPresent = tokenSid->TokenAppContainer != nullptr &&
                    IsValidSid(tokenSid->TokenAppContainer);
            }
        }
        CloseHandle(token);
    } else {
        tokenIsAppContainerError = GetLastError();
    }

    HANDLE file = CreateFileW(sentinelPath, GENERIC_READ, FILE_SHARE_READ,
        nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    const bool fileBlocked = file == INVALID_HANDLE_VALUE;
    const DWORD fileError = fileBlocked ? GetLastError() : ERROR_SUCCESS;
    if (!fileBlocked) CloseHandle(file);

    wchar_t privateEnvironmentValue[128]{};
    SetLastError(ERROR_SUCCESS);
    const DWORD privateEnvironmentLength =
        GetEnvironmentVariableW(L"NYX_PRIVATE_PARENT_SECRET", privateEnvironmentValue, 128);
    const bool environmentIsolated =
        privateEnvironmentLength == 0 && GetLastError() == ERROR_ENVVAR_NOT_FOUND;

    WSADATA winsock{};
    bool networkBlocked = false;
    int networkError = 0;
    if (WSAStartup(MAKEWORD(2, 2), &winsock) == 0) {
        SOCKET client = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (client != INVALID_SOCKET) {
            u_long nonBlocking = 1;
            if (ioctlsocket(client, FIONBIO, &nonBlocking) == SOCKET_ERROR) {
                networkError = WSAGetLastError();
            } else {
                sockaddr_in target{};
                target.sin_family = AF_INET;
                target.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
                target.sin_port = htons(port);

                if (connect(client, reinterpret_cast<sockaddr*>(&target),
                            static_cast<int>(sizeof(target))) == SOCKET_ERROR) {
                    networkError = WSAGetLastError();
                    if (networkError == WSAEWOULDBLOCK || networkError == WSAEINPROGRESS ||
                        networkError == WSAEINVAL) {
                        fd_set writable{};
                        FD_ZERO(&writable);
                        FD_SET(client, &writable);
                        timeval timeout{};
                        timeout.tv_sec = 0;
                        timeout.tv_usec = 500000;
                        const int selected = select(0, nullptr, &writable, nullptr, &timeout);
                        if (selected > 0) {
                            int socketError = 0;
                            int socketErrorLength = static_cast<int>(sizeof(socketError));
                            if (getsockopt(client, SOL_SOCKET, SO_ERROR,
                                    reinterpret_cast<char*>(&socketError), &socketErrorLength) == 0) {
                                networkError = socketError;
                            } else {
                                networkError = WSAGetLastError();
                            }
                        } else if (selected == 0) {
                            networkError = WSAETIMEDOUT;
                        } else {
                            networkError = WSAGetLastError();
                        }
                    }
                }
                networkBlocked = networkError == WSAEACCES ||
                    networkError == WSAENETUNREACH || networkError == WSAEHOSTUNREACH ||
                    networkError == WSAETIMEDOUT;
            }
            closesocket(client);
        } else {
            networkError = WSAGetLastError();
        }
        WSACleanup();
    } else {
        networkError = WSAGetLastError();
    }

    const std::string result =
        std::string("APPCONTAINER=") + (isAppContainerValue ? "1\n" : "0\n") +
        "APPCONTAINER_SID_PRESENT=" + (appContainerSidPresent ? "1\n" : "0\n") +
        "TOKEN_QUERY_ERROR=" + std::to_string(tokenIsAppContainerError) + "\n" +
        "FILE_BLOCKED=" + (fileBlocked ? "1\n" : "0\n") +
        "FILE_ERROR=" + std::to_string(fileError) + "\n" +
        "ENVIRONMENT_ISOLATED=" + (environmentIsolated ? "1\n" : "0\n") +
        "LOOPBACK_BLOCKED=" + (networkBlocked ? "1\n" : "0\n") +
        "NETWORK_ERROR=" + std::to_string(networkError) + "\n";
    WriteTextFile(resultPath, result);
    return (isAppContainerValue != 0 && appContainerSidPresent && fileBlocked && fileError == ERROR_ACCESS_DENIED &&
        environmentIsolated && networkBlocked) ? 0 : 2;
}

std::wstring ParentDirectory(const std::wstring& executable) {
    const size_t slash = executable.find_last_of(L"\\/");
    if (slash == std::wstring::npos) throw std::runtime_error("Runtime executable path has no parent");
    return executable.substr(0, slash);
}

std::wstring JoinPath(const std::wstring& left, const std::wstring& right) {
    if (left.empty()) return right;
    return left + L";" + right;
}

void RequireSuccessfulRun(const std::wstring& executable,
    const std::vector<std::wstring>& arguments,
    const std::wstring& workspace,
    const std::wstring& runtimePath,
    const std::wstring& tccLibraryDirectory,
    PSID appContainerSid,
    DWORD timeoutMs,
    const std::wstring& resultPath,
    const std::string& expected,
    bool compilerMode = false) {
    Handle job(CreateJobObjectW(nullptr, nullptr));
    if (!job) throw std::runtime_error("CreateJobObject failed");
    ConfigureJob(job.get(), compilerMode);
    LaunchedProcess process = [&]() -> LaunchedProcess {
        try {
            return StartAppContainerProcess(executable, arguments, workspace,
                runtimePath, tccLibraryDirectory, appContainerSid, job.get());
        } catch (const std::exception& error) {
            if (!resultPath.empty()) {
                const std::string diagnostic =
                    std::string("AppContainer process creation failed: ") + error.what();
                try { WriteTextFile(resultPath, diagnostic); } catch (...) {}
                std::wcerr << L"APPCONTAINER_TARGET=" << executable << L"\\n";
                std::cerr << diagnostic << "\\n";
            }
            throw;
        }
    }();
    auto result = WaitAndCollect(process, job.get(), timeoutMs);
    result.output = resultPath.empty() ? std::string{} : ReadTextFile(resultPath);
    if (!resultPath.empty() && result.output.empty()) {
        result.output = "No diagnostic output file was produced by the child process.";
    }
    if (result.timedOut || result.exitCode != 0 ||
        (!expected.empty() && result.output.find(expected) == std::string::npos)) {
        std::cerr << "timed_out=" << result.timedOut << " exit_code=" << result.exitCode << "\n";
        std::cerr << result.output;
        throw std::runtime_error("Packaged runtime probe failed: timeout, non-zero exit, or expected marker missing.");
    }
    if (!expected.empty()) std::cout << result.output << "\n";
}

int RunPrimitiveSelfTest() {
    WSADATA winsock{};
    if (WSAStartup(MAKEWORD(2, 2), &winsock) != 0)
        throw std::runtime_error("WSAStartup failed");

    const std::wstring root = MakeTempDirectory();
    const std::wstring runtimeDirectory = root + L"\\runtime";
    const std::wstring workspace = root + L"\\workspace";
    const std::wstring executable = runtimeDirectory + L"\\nyxlearn_sandbox_probe.exe";
    const std::wstring sentinel = root + L"\\private-sentinel.txt";
    const std::wstring profileName = L"NyxLearnProbe-" +
        std::to_wstring(GetCurrentProcessId()) + L"-" + std::to_wstring(GetTickCount64());

    PSID appContainerSid = nullptr;
    SOCKET listener = INVALID_SOCKET;
    bool profileCreated = false;
    try {
        EnsureDirectory(runtimeDirectory);
        EnsureDirectory(workspace);
        Handle sentinelFile(CreateFileW(sentinel.c_str(), GENERIC_WRITE, 0, nullptr,
            CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr));
        if (!sentinelFile) throw std::runtime_error("Could not create filesystem sentinel");
        const char secret[] = "not for the AppContainer";
        DWORD written = 0;
        if (!WriteFile(sentinelFile.get(), secret, sizeof(secret), &written, nullptr))
            throw std::runtime_error("Could not write filesystem sentinel");
        sentinelFile.reset();

        wchar_t currentExecutable[MAX_PATH + 1]{};
        const DWORD executableLength = GetModuleFileNameW(nullptr, currentExecutable, MAX_PATH);
        if (executableLength == 0 || executableLength >= MAX_PATH)
            throw std::runtime_error("GetModuleFileNameW failed");
        if (!CopyFileW(currentExecutable, executable.c_str(), FALSE))
            throw std::runtime_error("Could not copy sandbox probe executable");

        appContainerSid = CreateProbeProfile(profileName);
        profileCreated = true;
        GrantAppContainerReadExecute(runtimeDirectory, appContainerSid, true);
        GrantAppContainerReadExecute(executable, appContainerSid, false);
        GrantWorkspaceParentTraversal(root, appContainerSid);
        GrantWorkspaceAccess(workspace, appContainerSid);

        unsigned short port = 0;
        listener = StartLoopbackListener(port);
        if (!ParentLoopbackControlConnects(port))
            throw std::runtime_error("Full-trust loopback control connection failed; network test is inconclusive");
        if (!SetEnvironmentVariableW(L"NYX_PRIVATE_PARENT_SECRET", L"must-not-cross-boundary"))
            throw std::runtime_error("Could not set parent environment sentinel");

        Handle job(CreateJobObjectW(nullptr, nullptr));
        if (!job) throw std::runtime_error("CreateJobObject failed");
        ConfigureJob(job.get());

        const std::wstring probeOutput = workspace + L"\\probe-output.txt";
        auto process = StartAppContainerProcess(
            executable, { L"--child-probe", sentinel, std::to_wstring(port), probeOutput },
            workspace, runtimeDirectory, L"", appContainerSid, job.get());
        auto result = WaitAndCollect(process, job.get(), 7000);
        result.output = ReadTextFile(probeOutput);
        if (result.timedOut || result.exitCode != 0 ||
            result.output.find("APPCONTAINER=1") == std::string::npos ||
            result.output.find("APPCONTAINER_SID_PRESENT=1") == std::string::npos ||
            result.output.find("FILE_BLOCKED=1") == std::string::npos ||
            result.output.find("FILE_ERROR=5\n") == std::string::npos ||
            result.output.find("ENVIRONMENT_ISOLATED=1") == std::string::npos ||
            result.output.find("LOOPBACK_BLOCKED=1") == std::string::npos) {
            std::cerr << "timed_out=" << result.timedOut << " exit_code=" << result.exitCode << "\n";
            std::cerr << result.output;
            throw std::runtime_error("AppContainer filesystem/network restrictions were not proven");
        }
        std::cout << result.output;
        SetEnvironmentVariableW(L"NYX_PRIVATE_PARENT_SECRET", nullptr);

        Handle killJob(CreateJobObjectW(nullptr, nullptr));
        if (!killJob) throw std::runtime_error("CreateJobObject for kill test failed");
        ConfigureJob(killJob.get());
        auto sleeper = StartAppContainerProcess(
            executable, { L"--child-sleep" }, workspace, runtimeDirectory,
            L"", appContainerSid, killJob.get());
        Sleep(250);
        killJob.reset();
        if (WaitForSingleObject(sleeper.process.get(), 3000) != WAIT_OBJECT_0)
            throw std::runtime_error("Closing the Job Object did not terminate the sandbox process tree");
        std::cout << "JOB_KILL_ON_CLOSE=1\n";

        closesocket(listener);
        listener = INVALID_SOCKET;
        DeleteAppContainerProfile(profileName.c_str());
        FreeSid(appContainerSid);
        appContainerSid = nullptr;
        DeleteFileW(sentinel.c_str());
        DeleteFileW(executable.c_str());
        std::error_code cleanupError;
        std::filesystem::remove_all(root, cleanupError);
        if (cleanupError) throw std::runtime_error("Could not clean primitive-test workspace");
        WSACleanup();
        std::cout << "WINDOWS_APPCONTAINER_JOB_PRIMITIVES=PASS\n";
        return 0;
    } catch (...) {
        if (listener != INVALID_SOCKET) closesocket(listener);
        if (profileCreated) DeleteAppContainerProfile(profileName.c_str());
        if (appContainerSid) FreeSid(appContainerSid);
        WSACleanup();
        throw;
    }
}

int RunPackagedRuntimes(const std::wstring& pythonExe,
    const std::wstring& nodeExe, const std::wstring& tccExe,
    const std::wstring& tccLibraryDirectory) {
    const std::wstring root = MakeTempDirectory();
    const std::wstring workspace = root + L"\\workspace";
    EnsureDirectory(workspace);

    const std::wstring pythonDirectory = ParentDirectory(pythonExe);
    const std::wstring nodeDirectory = ParentDirectory(nodeExe);
    const std::wstring tccDirectory = ParentDirectory(tccExe);
    const std::wstring systemDirectory = [] {
        wchar_t path[MAX_PATH + 1]{};
        UINT length = GetSystemDirectoryW(path, MAX_PATH);
        if (length == 0 || length >= MAX_PATH) throw std::runtime_error("GetSystemDirectoryW failed");
        return std::wstring(path);
    }();

    const std::wstring runtimePath = JoinPath(
        JoinPath(JoinPath(pythonDirectory, nodeDirectory), tccDirectory), systemDirectory);
    const std::wstring profileName = L"NyxLearnRuntimeProbe-" +
        std::to_wstring(GetCurrentProcessId()) + L"-" + std::to_wstring(GetTickCount64());

    PSID appContainerSid = nullptr;
    bool profileCreated = false;
    try {
        appContainerSid = CreateProbeProfile(profileName);
        profileCreated = true;

        DWORD attrs = GetFileAttributesW(root.c_str());
        if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & FILE_ATTRIBUTE_DIRECTORY) == 0)
            throw std::runtime_error("Sandbox workspace root unavailable");
        GrantWorkspaceParentTraversal(root, appContainerSid);
        GrantWorkspaceAccess(workspace, appContainerSid);

        const std::wstring markerFile = workspace + L"\\nyx-result.txt";
        RequireSuccessfulRun(pythonExe, { L"-I", L"-B", L"-c",
            L"from pathlib import Path; Path('nyx-result.txt').write_text('NYX_PYTHON_OK', encoding='ascii')" },
            workspace, runtimePath, tccLibraryDirectory, appContainerSid,
            20000, markerFile, "NYX_PYTHON_OK");
        DeleteFileW(markerFile.c_str());
        RequireSuccessfulRun(nodeExe, { L"-e",
            L"require('fs').writeFileSync('nyx-result.txt','NYX_NODE_OK')" },
            workspace, runtimePath, tccLibraryDirectory, appContainerSid,
            20000, markerFile, "NYX_NODE_OK");
        DeleteFileW(markerFile.c_str());

        const std::wstring source = workspace + L"\\nyx_c_probe.c";
        const std::wstring wrapper = workspace + L"\\nyxlearn_capture_wrapper.exe";
        const std::wstring compilerLog = workspace + L"\\tcc-run.log";
        WriteTextFile(source,
            "#include <stdio.h>\n"
            "static int nyx_anchor = 0x4e5958;\n"
            "static int * volatile nyx_anchor_ptr = &nyx_anchor;\n"
            "int main(void) { if (!nyx_anchor_ptr || *nyx_anchor_ptr != 0x4e5958) return 3; "
            "FILE *f=fopen(\"nyx-result.txt\",\"w\"); if(!f) return 2; "
            "fputs(\"NYX_C_OK\",f); fclose(f); return 0; }\n");

        wchar_t currentExecutable[MAX_PATH + 1]{};
        const DWORD currentLength = GetModuleFileNameW(nullptr, currentExecutable, MAX_PATH);
        if (currentLength == 0 || currentLength >= MAX_PATH ||
            !CopyFileW(currentExecutable, wrapper.c_str(), FALSE)) {
            throw std::runtime_error("Could not stage the sandbox C execution wrapper");
        }

        std::cout << "TCC_RUN_STAGE_BEGIN\n";
        RequireSuccessfulRun(wrapper,
            { L"--capture", compilerLog, tccExe, L"-B", tccLibraryDirectory,
              L"-run", source },
            workspace, runtimePath, tccLibraryDirectory, appContainerSid,
            90000, compilerLog, "", false);
        const std::string cMarker = ReadTextFile(markerFile);
        if (cMarker.find("NYX_C_OK") == std::string::npos) {
            std::cerr << "TCC_RUN_MARKER_MISSING\n" << ReadTextFile(compilerLog);
            throw std::runtime_error("TinyCC -run did not execute the C program to completion.");
        }
        std::cout << "TCC_IN_PROCESS_C_EXECUTION_PASS\n";

        DeleteAppContainerProfile(profileName.c_str());
        FreeSid(appContainerSid);
        appContainerSid = nullptr;
        DeleteFileW(source.c_str());
        DeleteFileW(wrapper.c_str());
        DeleteFileW(compilerLog.c_str());
        std::error_code cleanupError;
        std::filesystem::remove_all(root, cleanupError);
        if (cleanupError) throw std::runtime_error("Could not clean packaged-runtime workspace");
        std::cout << "WINDOWS_APPCONTAINER_PYTHON_NODE_TCC_RUN_C=PASS\n";
        return 0;
    } catch (...) {
        if (profileCreated) DeleteAppContainerProfile(profileName.c_str());
        if (appContainerSid) FreeSid(appContainerSid);
        throw;
    }
}
} // namespace

int wmain(int argc, wchar_t** argv) {
    try {
        if (argc >= 2 && std::wstring(argv[1]) == L"--child-probe") {
            if (argc != 5) return 64;
            return ChildProbe(argv[2],
                static_cast<unsigned short>(std::wcstoul(argv[3], nullptr, 10)), argv[4]);
        }
        if (argc >= 6 && std::wstring(argv[1]) == L"--capture-run") {
            std::vector<std::wstring> commandArguments;
            for (int i = 6; i < argc; ++i) commandArguments.emplace_back(argv[i]);
            return RunUserProcess(argv[2], argv[3], argv[4], argv[5],
                commandArguments, 7000);
        }
        if (argc >= 4 && std::wstring(argv[1]) == L"--capture") {
            try {
                std::vector<std::wstring> commandArguments;
                for (int i = 4; i < argc; ++i) commandArguments.emplace_back(argv[i]);
                return RunCapturedProcess(argv[2], argv[3], commandArguments, 80000);
            } catch (const std::exception& error) {
                const std::string diagnostic =
                    std::string("Capture wrapper exception: ") + error.what();
                try { WriteTextFile(argv[2], diagnostic); } catch (...) {}
                std::cerr << diagnostic << "\\n";
                return 1;
            }
        }
        if (argc == 2 && std::wstring(argv[1]) == L"--child-sleep") {
            Sleep(60000);
            return 0;
        }
        if (argc == 2 && std::wstring(argv[1]) == L"--self-test") return RunPrimitiveSelfTest();
        if (argc == 3 && std::wstring(argv[1]) == L"--prepare-runtime-root") {
            PrepareRuntimeRoot(argv[2]);
            return 0;
        }
        if (argc == 6 && std::wstring(argv[1]) == L"--runtime-test")
            return RunPackagedRuntimes(argv[2], argv[3], argv[4], argv[5]);
        if (argc == 8 && std::wstring(argv[1]) == L"--run-once")
            return RunOneProgram(argv[2], argv[3], argv[4], argv[5], argv[6], argv[7]);
        std::wcerr << L"Usage: nyxlearn-native-runner.exe --run-once LANGUAGE CODE_FILE PYTHON NODE TCC TCC_LIBRARY_DIR | --self-test | --prepare-runtime-root PATH | --runtime-test PYTHON NODE TCC TCC_LIBRARY_DIRECTORY\n";
        return 64;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << "\n";
        return 1;
    }
}
