Name:           dno-remove-programms
Version:        1.2.0
Release:        1%{?dist}
Summary:        Удаление программ для МОС и РОСА
License:        MIT
Group:          System/Configuration/Packaging
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  python3
BuildRequires:  desktop-file-utils
Requires:       python3 >= 3.8
Requires:       python3-qt5-widgets
Requires:       python3-dnf
Requires:       python3-rpm
Requires:       dnf >= 4
Requires:       dnf < 5
Requires:       rpm
Requires:       polkit

%description
DNO.Remove_programms — русский графический интерфейс удаления RPM-пакетов.
Проверяет зависимости и защищает критические компоненты системы.
Графическая часть работает без прав администратора.

%prep
%setup -q

%build
# Приложение на Python не требует компиляции.

%install
install -Dpm 0755 mos-app-remover-gui %{buildroot}%{_bindir}/mos-app-remover-gui
install -Dpm 0755 mos-app-remover-backend %{buildroot}/usr/libexec/mos-app-remover-backend
ln -s mos-app-remover-gui %{buildroot}%{_bindir}/dno-remove-programms
install -Dpm 0644 ru.mos.app-remover.policy %{buildroot}%{_datadir}/polkit-1/actions/ru.mos.app-remover.policy
install -Dpm 0644 mos-app-remover.desktop %{buildroot}%{_datadir}/applications/mos-app-remover.desktop

%check
python3 -m unittest discover -s tests -v
desktop-file-validate mos-app-remover.desktop

%files
%license LICENSE
%doc README.ru.md SECURITY.ru.md
%attr(0755,root,root) %{_bindir}/mos-app-remover-gui
%{_bindir}/dno-remove-programms
%attr(0755,root,root) /usr/libexec/mos-app-remover-backend
%attr(0644,root,root) %{_datadir}/polkit-1/actions/ru.mos.app-remover.policy
%{_datadir}/applications/mos-app-remover.desktop

%changelog
* Fri Nov 27 2026 Разработчики DNO.Remove_programms - 1.2.0-1
- Выбор нескольких программ галочками и единая защищённая транзакция удаления.

* Wed Nov 25 2026 Разработчики DNO.Remove_programms - 1.1.1-2
- Исправлены метаданные RPM для совместимости с графическими менеджерами пакетов.

* Wed Nov 25 2026 Разработчики DNO.Remove_programms - 1.1.1-1
- Исправлена обработка RPM-пакетов с отсутствующими размером или датой установки.

* Mon Nov 23 2026 Разработчики DNO.Remove_programms - 1.1.0-1
- Выбор программы и просмотр полного списка удаления перед авторизацией.

* Sun Nov 22 2026 Разработчики DNO.Remove_programms - 1.0.0-1
- Первая версия с проверкой полного состава удаления и подтверждением транзакции.

