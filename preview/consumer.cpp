// Windows C++20 loopback contract probe. Read a bounded image from stdin.
#include <windows.h>
#include <winhttp.h>
#include <fcntl.h>
#include <io.h>
#include <array>
#include <iostream>
#include <string>
#include <memory>

using Handle = std::unique_ptr<void, decltype(&WinHttpCloseHandle)>;
int main(int argc, char **argv) {
  if (argc != 2) return 2;
  std::string key(argv[1]);
  if (key.size()!=32 || key.find_first_not_of("0123456789abcdef")!=std::string::npos)
    return 2;
  _setmode(_fileno(stdin), _O_BINARY);
  std::string media;
  std::array<char,16384> block{};
  while (std::cin.read(block.data(),block.size()) || std::cin.gcount()) {
    media.append(block.data(),std::cin.gcount());
    if (media.size()>16*1024*1024) return 2;
  }
  if (media.empty()) return 2;
  Handle session(WinHttpOpen(L"ERS-Consumer", WINHTTP_ACCESS_TYPE_NO_PROXY,
      WINHTTP_NO_PROXY_NAME,WINHTTP_NO_PROXY_BYPASS,0),WinHttpCloseHandle);
  if (!session || !WinHttpSetTimeouts(session.get(),3000,3000,6000,38000)) return 3;
  Handle connection(WinHttpConnect(session.get(),L"127.0.0.1",8765,0),WinHttpCloseHandle);
  if (!connection) return 3;
  Handle request(WinHttpOpenRequest(connection.get(),L"POST",L"/api/infer",nullptr,
      WINHTTP_NO_REFERER,WINHTTP_DEFAULT_ACCEPT_TYPES,0),WinHttpCloseHandle);
  DWORD disable=WINHTTP_DISABLE_REDIRECTS|WINHTTP_DISABLE_COOKIES;
  if (!request || !WinHttpSetOption(request.get(),WINHTTP_OPTION_DISABLE_FEATURE,&disable,sizeof(disable))) return 3;
  std::wstring headers=L"Origin: http://127.0.0.1:8765\r\nContent-Type: application/octet-stream\r\nX-ERS: preview-v1\r\nX-Request-ID: ";
  headers+=std::wstring(key.begin(),key.end())+L"\r\nX-Parts: {\"vision\":"+std::to_wstring(media.size())+L"}\r\n";
  auto size=static_cast<DWORD>(media.size());
  if (!WinHttpSendRequest(request.get(),headers.c_str(),-1,media.data(),size,size,0)
      || !WinHttpReceiveResponse(request.get(),nullptr)) return 4;
  DWORD status=0, len=sizeof(status);
  if (!WinHttpQueryHeaders(request.get(),WINHTTP_QUERY_STATUS_CODE|WINHTTP_QUERY_FLAG_NUMBER,
      WINHTTP_HEADER_NAME_BY_INDEX,&status,&len,WINHTTP_NO_HEADER_INDEX) || status!=200) return 5;
  DWORD n=0,total=0;
  do {
    if (!WinHttpReadData(request.get(),block.data(),block.size(),&n)) return 6;
    total+=n;
    if (total>1024*1024) return 6;
    std::cout.write(block.data(),n);
  } while(n);
}
