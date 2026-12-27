#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include <userenv.h>
#include <aclapi.h>

#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

#pragma comment(lib, "userenv.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "aclapi.lib")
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

std::wstring WinError(const wchar_t* operation, DWORD error = GetLastError()) {
    wchar_t* message = nullptr;
    const DWORD size = FormatMessageW(
        FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS,
        nullptr, error, MAKELANGID(LANG_NEUTRAL, SUBLANG_DEFAULT),
        reinterpret_cast<LPWSTR>(&message), 0, nullptr);
    std::wstring result = operation;
    result += L" failed (";
    result += std::to_wstring(error);
    result += L")";
    if (size && message) {
        result += L": ";
        result += message;
        LocalFree(message);
    }
    return result;
}

void Check(BOOL ok, const wchar_t* operation) {
    if (!ok) throw std::runtime_error("Win32 operation failed");
    (void)operation;
}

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

void GrantAppContainerReadExecute(const std::wstring& path, PSID appContainerSid,
                                  bool inheritToChildren) {
    PACL oldDacl = nullptr;
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    DWORD status = GetNamedSecurityInfoW(
        const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
        nullptr, nullptr, &oldDacl, nullptr, &descriptor);
    if (status != ERROR_SUCCESS) throw std::runtime_error("GetNamedSecurityInfoW failed");

    EXPLICIT_ACCESSW access{};
    access.grfAccessPermissions = FILE_GENERIC_READ | FILE_GENERIC_EXECUTE;
    access.grfAccessMode = GRANT_ACCESS;
    access.grfInheritance = inheritToChildren
        ? (CONTAINER_INHERIT_ACE | OBJECT_INHERIT_ACE)
        : NO_INHERITANCE;
    BuildTrusteeWithSidW(&access.Trustee, appContainerSid);

    PACL newDacl = nullptr;
    status = SetEntriesInAclW(1, &access, oldDacl, &newDacl);
    if (status == ERROR_SUCCESS) {
        status = SetNamedSecurityInfoW(
            const_cast<LPWSTR>(path.c_str()), SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION, nullptr, nullptr, newDacl, nullptr);
    }
    if (newDacl) LocalFree(newDacl);
    if (descriptor) LocalFree(descriptor);
    if (status != ERROR_SUCCESS) throw std::runtime_error("Could not grant AppContainer access");
}

PSID CreateProbeProfile(const std::wstring& name) {
    PSID sid = nullptr;
    HRESULT hr = CreateAppContainerProfile(
        name.c_str(), L"NyxLearn sandbox probe",
        L"Temporary no-capability AppContainer used by automated tests",
        nullptr, 0, &sid);
    if (FAILED(hr)) {
        if (hr == HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS)) {
            hr = DeriveAppContainerSidFromAppContainerName(name.c_str(), &sid);
        }
        if (FAILED(hr)) throw std::runtime_error("Create/derive AppContainer profile failed");
    }
    return sid;
}

void ConfigureJob(HANDLE job) {
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags =
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE |
        JOB_OBJECT_LIMIT_ACTIVE_PROCESS |
        JOB_OBJECT_LIMIT_PROCESS_MEMORY |
        JOB_OBJECT_LIMIT_JOB_MEMORY;
    limits.BasicLimitInformation.ActiveProcessLimit = 8;
    limits.ProcessMemoryLimit = 128ull * 1024ull * 1024ull;
    limits.JobMemoryLimit = 256ull * 1024ull * 1024ull;
    if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation,
                                 &limits, sizeof(limits))) {
        throw std::runtime_error("Could not set Job Object memory/process limits");
    }

    JOBOBJECT_CPU_RATE_CONTROL_INFORMATION cpu{};
    cpu.ControlFlags = JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP;
    cpu.CpuRate = 2000; // 20% of one logical processor.
    if (!SetInformationJobObject(job, JobObjectCpuRateControlInformation,
                                 &cpu, sizeof(cpu))) {
        throw std::runtime_error("Could not set Job Object CPU limit");
    }
}

struct LaunchedProcess {
    Handle process;
    Handle thread;
    Handle output;
};

LaunchedProcess StartAppContainerProcess(
    const std::wstring& executable,
    const std::vector<std::wstring>& arguments,
    const std::wstring& workingDirectory,
    PSID appContainerSid,
    HANDLE job) {

    SECURITY_ATTRIBUTES inheritable{};
    inheritable.nLength = sizeof(inheritable);
    inheritable.bInheritHandle = TRUE;

    HANDLE readRaw = nullptr;
    HANDLE writeRaw = nullptr;
    if (!CreatePipe(&readRaw, &writeRaw, &inheritable, 0))
        throw std::runtime_error("CreatePipe failed");
    Handle outputRead(readRaw);
    Handle outputWrite(writeRaw);
    if (!SetHandleInformation(outputRead.get(), HANDLE_FLAG_INHERIT, 0))
        throw std::runtime_error("SetHandleInformation failed");

    Handle nullInput(CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                 &inheritable, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr));
    if (!nullInput) throw std::runtime_error("Could not open NUL stdin");

    SIZE_T attributeBytes = 0;
    InitializeProcThreadAttributeList(nullptr, 2, 0, &attributeBytes);
    std::vector<unsigned char> attributeStorage(attributeBytes);
    auto* attributes = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributeStorage.data());
    if (!InitializeProcThreadAttributeList(attributes, 2, 0, &attributeBytes))
        throw std::runtime_error("InitializeProcThreadAttributeList failed");

    SECURITY_CAPABILITIES capabilities{};
    capabilities.AppContainerSid = appContainerSid;
    capabilities.CapabilityCount = 0;
    capabilities.Capabilities = nullptr;

    HANDLE inheritedHandles[] = { nullInput.get(), outputWrite.get() };
    bool attributesReady = false;
    if (!UpdateProcThreadAttribute(attributes, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
                                   &capabilities, sizeof(capabilities), nullptr, nullptr) ||
        !UpdateProcThreadAttribute(attributes, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                   inheritedHandles, sizeof(inheritedHandles), nullptr, nullptr)) {
        DeleteProcThreadAttributeList(attributes);
        throw std::runtime_error("UpdateProcThreadAttribute failed");
    }
    attributesReady = true;

    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = nullInput.get();
    startup.StartupInfo.hStdOutput = outputWrite.get();
    startup.StartupInfo.hStdError = outputWrite.get();
    startup.lpAttributeList = attributes;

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
        EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_NO_WINDOW,
        nullptr, workingDirectory.c_str(),
        reinterpret_cast<LPSTARTUPINFOW>(&startup), &processInfo);

    if (attributesReady) DeleteProcThreadAttributeList(attributes);
    if (!created) throw std::runtime_error("CreateProcessW in AppContainer failed");

    Handle process(processInfo.hProcess);
    Handle thread(processInfo.hThread);
    outputWrite.reset();
    nullInput.reset();

    if (!AssignProcessToJobObject(job, process.get())) {
        TerminateProcess(process.get(), ERROR_ACCESS_DENIED);
        WaitForSingleObject(process.get(), 2000);
        throw std::runtime_error("AssignProcessToJobObject failed");
    }
    if (ResumeThread(thread.get()) == static_cast<DWORD>(-1)) {
        TerminateJobObject(job, ERROR_PROCESS_ABORTED);
        throw std::runtime_error("ResumeThread failed");
    }
    return { std::move(process), std::move(thread), std::move(outputRead) };
}

std::string ReadAll(HANDLE pipe) {
    std::string output;
    char buffer[1024];
    DWORD read = 0;
    while (ReadFile(pipe, buffer, sizeof(buffer), &read, nullptr) && read > 0) {
        if (output.size() < 8192) {
            const size_t keep = std::min<size_t>(read, 8192 - output.size());
            output.append(buffer, keep);
        }
    }
    return output;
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
    int addressLength = sizeof(address);
    if (getsockname(listener, reinterpret_cast<sockaddr*>(&address), &addressLength) == SOCKET_ERROR) {
        closesocket(listener);
        throw std::runtime_error("getsockname failed");
    }
    port = ntohs(address.sin_port);
    return listener;
}

int ChildProbe(const wchar_t* sentinelPath, unsigned short port) {
    HANDLE token = nullptr;
    BOOL isAppContainer = FALSE;
    if (OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) {
        GetTokenInformation(token, TokenIsAppContainer, &isAppContainer,
                            sizeof(isAppContainer), nullptr);
        CloseHandle(token);
    }

    HANDLE file = CreateFileW(sentinelPath, GENERIC_READ, FILE_SHARE_READ,
                              nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    const bool fileBlocked = file == INVALID_HANDLE_VALUE;
    if (!fileBlocked) CloseHandle(file);

    WSADATA winsock{};
    bool networkBlocked = false;
    if (WSAStartup(MAKEWORD(2, 2), &winsock) == 0) {
        SOCKET client = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (client != INVALID_SOCKET) {
            sockaddr_in target{};
            target.sin_family = AF_INET;
            target.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
            target.sin_port = htons(port);
            networkBlocked = connect(client, reinterpret_cast<sockaddr*>(&target),
                                     sizeof(target)) == SOCKET_ERROR;
            closesocket(client);
        }
        WSACleanup();
    }

    const std::string result =
        std::string("APPCONTAINER=") + (isAppContainer ? "1\n" : "0\n") +
        "FILE_BLOCKED=" + (fileBlocked ? "1\n" : "0\n") +
        "LOOPBACK_BLOCKED=" + (networkBlocked ? "1\n" : "0\n");
    DWORD written = 0;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), result.data(),
              static_cast<DWORD>(result.size()), &written, nullptr);

    return (isAppContainer && fileBlocked && networkBlocked) ? 0 : 2;
}

int RunSelfTest() {
    WSADATA winsock{};
    if (WSAStartup(MAKEWORD(2, 2), &winsock) != 0)
        throw std::runtime_error("WSAStartup failed");

    const std::wstring root = MakeTempDirectory();
    const std::wstring runtimeDirectory = root + L"\\runtime";
    const std::wstring executable = runtimeDirectory + L"\\nyxlearn_sandbox_probe.exe";
    const std::wstring sentinel = root + L"\\private-sentinel.txt";
    const std::wstring profileName = L"NyxLearnProbe-" +
        std::to_wstring(GetCurrentProcessId()) + L"-" + std::to_wstring(GetTickCount64());

    PSID appContainerSid = nullptr;
    SOCKET listener = INVALID_SOCKET;
    bool profileCreated = false;
    try {
        if (!CreateDirectoryW(runtimeDirectory.c_str(), nullptr))
            throw std::runtime_error("Could not create runtime directory");
        HANDLE sentinelFile = CreateFileW(sentinel.c_str(), GENERIC_WRITE, 0, nullptr,
                                          CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (sentinelFile == INVALID_HANDLE_VALUE)
            throw std::runtime_error("Could not create filesystem sentinel");
        const char secret[] = "not for the AppContainer";
        DWORD written = 0;
        WriteFile(sentinelFile, secret, sizeof(secret), &written, nullptr);
        CloseHandle(sentinelFile);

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

        unsigned short port = 0;
        listener = StartLoopbackListener(port);

        Handle job(CreateJobObjectW(nullptr, nullptr));
        if (!job) throw std::runtime_error("CreateJobObject failed");
        ConfigureJob(job.get());

        auto process = StartAppContainerProcess(
            executable, { L"--child-probe", sentinel, std::to_wstring(port) },
            runtimeDirectory, appContainerSid, job.get());
        const DWORD wait = WaitForSingleObject(process.process.get(), 7000);
        if (wait == WAIT_TIMEOUT) {
            TerminateJobObject(job.get(), ERROR_TIMEOUT);
            throw std::runtime_error("Sandbox child exceeded the 7-second probe timeout");
        }
        if (wait != WAIT_OBJECT_0) throw std::runtime_error("WaitForSingleObject failed");
        const std::string output = ReadAll(process.output.get());
        DWORD exitCode = 0;
        if (!GetExitCodeProcess(process.process.get(), &exitCode))
            throw std::runtime_error("GetExitCodeProcess failed");
        if (exitCode != 0 || output.find("APPCONTAINER=1") == std::string::npos ||
            output.find("FILE_BLOCKED=1") == std::string::npos ||
            output.find("LOOPBACK_BLOCKED=1") == std::string::npos) {
            std::cerr << output;
            throw std::runtime_error("AppContainer filesystem/network restrictions were not proven");
        }
        std::cout << output;

        Handle killJob(CreateJobObjectW(nullptr, nullptr));
        if (!killJob) throw std::runtime_error("CreateJobObject for kill test failed");
        ConfigureJob(killJob.get());
        auto sleeper = StartAppContainerProcess(
            executable, { L"--child-sleep" }, runtimeDirectory, appContainerSid, killJob.get());
        Sleep(250);
        killJob.reset(); // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE must terminate the process.
        const DWORD killed = WaitForSingleObject(sleeper.process.get(), 3000);
        if (killed != WAIT_OBJECT_0)
            throw std::runtime_error("Closing the Job Object did not terminate the sandbox process tree");
        std::cout << "JOB_KILL_ON_CLOSE=1\n";

        closesocket(listener);
        listener = INVALID_SOCKET;
        DeleteAppContainerProfile(profileName.c_str());
        FreeSid(appContainerSid);
        appContainerSid = nullptr;
        DeleteFileW(sentinel.c_str());
        DeleteFileW(executable.c_str());
        RemoveDirectoryW(runtimeDirectory.c_str());
        RemoveDirectoryW(root.c_str());
        WSACleanup();
        std::cout << "WINDOWS_APPContainer_JOB_PROBE=PASS\n";
        return 0;
    } catch (...) {
        if (listener != INVALID_SOCKET) closesocket(listener);
        if (profileCreated) DeleteAppContainerProfile(profileName.c_str());
        if (appContainerSid) FreeSid(appContainerSid);
        WSACleanup();
        throw;
    }
}

} // namespace

int wmain(int argc, wchar_t** argv) {
    try {
        if (argc >= 2 && std::wstring(argv[1]) == L"--child-probe") {
            if (argc != 4) return 64;
            return ChildProbe(argv[2], static_cast<unsigned short>(_wtoi(argv[3])));
        }
        if (argc >= 2 && std::wstring(argv[1]) == L"--child-sleep") {
            Sleep(60000);
            return 0;
        }
        if (argc == 2 && std::wstring(argv[1]) == L"--self-test") return RunSelfTest();
        std::wcerr << L"Usage: nyxlearn_sandbox_probe.exe --self-test\n";
        return 64;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << "\n";
        return 1;
    }
}
