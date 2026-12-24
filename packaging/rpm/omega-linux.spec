Name:           omega-linux
Version:        0.3.0
Release:        1%{?dist}
Packager:       Void Warden Bob
Summary:        Run the Kill Team Omega mod loader for Space Marine 2 on Linux
License:        LicenseRef-proprietary
URL:            https://github.com/Watch-Fortress-Jericho-Deathguard/linux-omega-launcher
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch

# The loader's .pyc files only load on the Python they were built with (3.14). Fedora's uv doesn't download Pythons,
# so 3.14 comes from Fedora. The window's Python packages are set up per user on first run, with uv.
Requires:       uv
Requires:       python3.14
Requires:       libnotify
Requires:       wl-clipboard
Requires:       xdg-utils
# For the GTK window (WebKitGTK). Without these the loader uses a Qt window instead.
Recommends:     python3.14-devel gcc pkgconf-pkg-config glib2-devel gobject-introspection-devel cairo-devel cairo-gobject-devel webkit2gtk4.1

%description
omega-linux runs the Omega Loader (the Kill Team Omega mod loader for Warhammer 40,000: Space Marine 2) on Linux, with the
game in Steam and Proton. It contains none of the loader's code and none of the game's files: run
`omega-linux install ~/Downloads/Omega_Loader.exe` once with your own copy of the loader, or open Omega Loader from the
applications menu and choose the file.

Omega Loader by Hunt Master Jack. Linux port by Void Warden Bob.

%prep
%autosetup

%build

%install
install -d %{buildroot}%{_datadir}/%{name}
cp -r bin omega_linux %{buildroot}%{_datadir}/%{name}/
find %{buildroot}%{_datadir}/%{name} -name __pycache__ -prune -exec rm -rf {} +
install -d %{buildroot}%{_bindir}
ln -s ../share/%{name}/bin/omega-linux %{buildroot}%{_bindir}/omega-linux
install -Dm644 packaging/rpm/omega-loader.desktop %{buildroot}%{_datadir}/applications/omega-loader.desktop
install -Dm644 packaging/rpm/omega-loader.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/omega-loader.svg

%files
%doc README.md
%{_bindir}/omega-linux
%{_datadir}/%{name}/
%{_datadir}/applications/omega-loader.desktop
%{_datadir}/icons/hicolor/scalable/apps/omega-loader.svg

%changelog
* Thu Dec 24 2026 Void Warden Bob - 0.3.0-1
- Proximity Chat: Omega Voice under the game's Proton, through a small Windows go-between

* Thu Dec 24 2026 Void Warden Bob - 0.2.0-1
- First RPM: Fedora's python3.14 and uv; Flatpak support in the same code
