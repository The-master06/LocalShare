# LocalShare

LocalShare makes it easy to move files between computers and phones on the same local network. Choose a folder to share, open the host panel, and let guests connect from a browser using a QR code or join code. Guests can download shared files and send files back to a separate receiving folder.

LocalShare runs on the host computer and transfers files directly over the local network. It does not require a cloud account or upload files to a cloud service.

## Features

- Browse and download files from a folder you choose.
- Upload files from a guest device to a separate folder on the host.
- Join with a QR code, an easy-to-read join code, and a session PIN.
- Pause, resume, and cancel transfers in the guest browser.
- Run from a desktop window or use the classic terminal interface.

## Run from source

Install Python 3.10 or later, then install the project dependencies. The
Windows release build uses Python 3.14; Ubuntu builds use the distribution's
Python 3, which must also be 3.10 or later:

```bash
python -m pip install -r requirements.txt
python localshare.py
```

The host panel opens in the embedded desktop window when available, or in your browser. To use the terminal interface instead:

```bash
python localshare.py --terminal
```

On Linux, the desktop window requires GTK 3 and WebKit2GTK 4.1 system libraries. If the embedded window is unavailable, LocalShare can open the host panel in a browser.

For Windows and Ubuntu installer build instructions, see the [build guide](LocalShare_PC_Build_Guide.md).

## Downloads

Tagged GitHub releases provide:

- **Windows offline:** [LocalShare-Setup.exe](https://github.com/The-master06/LocalShare/releases/latest/download/LocalShare-Setup.exe) bundles the signed WebView2 standalone runtime.
- **Windows online:** [LocalShare-Setup-Online.exe](https://github.com/The-master06/LocalShare/releases/latest/download/LocalShare-Setup-Online.exe) uses Microsoft's signed bootstrapper and downloads WebView2 only if it is missing.
- **Ubuntu 24.04 x64:** [Debian package](https://github.com/The-master06/LocalShare/releases/latest/download/LocalShare-Ubuntu-24.04-amd64.deb) declares GTK 3 and WebKit2GTK 4.1 dependencies.
- **Ubuntu online install:** [install_localshare_online.sh](https://github.com/The-master06/LocalShare/releases/latest/download/install_localshare_online.sh) downloads the package and asks apt to install it with its dependencies.

Maintainers can publish a release by pushing a version tag such as `v1.0.0`. The Windows workflow requires the official Microsoft-signed WebView2 Evergreen Standalone x64 installer URL in the repository Actions variable `WEBVIEW2_STANDALONE_URL`; it downloads and verifies the small bootstrapper separately for the online setup.

## Safe use

LocalShare uses unencrypted HTTP. Use it only on a trusted local network, and share the session PIN only with intended guests. Stop sharing when you are finished; this invalidates guest sessions.

The folder selected for sharing is available to guests for browsing and downloading. Files guests upload are stored separately in the receiving folder.

## Contributing

Suggestions, improvements, and code contributions are welcome. Bring your own touch to LocalShare and help it grow by sharing an idea or submitting a pull request.
