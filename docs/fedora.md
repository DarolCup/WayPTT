# WayPTT 0.2.0 — Fedora KDE Plasma

Поддержка обычной Fedora KDE Plasma с `dnf`, PipeWire и локальной графической
сессией. Hyprland, Waybar, wofi и rofi не нужны. Настройки открываются через
родной KDialog, значок рации появляется в системном трее Plasma.

## Скачать и установить

Откройте Konsole от обычного пользователя и выполните:

```sh
sudo dnf install -y git
git clone https://github.com/DarolCup/WayPTT.git
cd WayPTT
bash scripts/install-fedora.sh
```

Репозиторий сейчас приватный: для клонирования нужна авторизация GitHub
(например, настроенный SSH и адрес `git@github.com:DarolCup/WayPTT.git`).
Можно вместо Git открыть [релизы](https://github.com/DarolCup/WayPTT/releases),
скачать архив версии **v0.2.0**, распаковать его, открыть Konsole в распакованной
папке и выполнить `bash scripts/install-fedora.sh`.

Скрипт запросит sudo для установки зависимостей, загрузки `uinput` и настройки
udev. Само приложение и оба сервиса работают от вашего пользователя.
Устанавливаются `python3`, `python3-pip`, `python3-devel`, `gcc`, `kernel-headers`,
`pulseaudio-utils` (содержит `pactl`), `pipewire-pulseaudio` и `kdialog`.
Приложение получает отдельное Python-окружение в `~/.local/share/wayptt/venv`.
Существующий конфиг сохраняется. Сервисы запускаются сразу и при следующих
входах в графическую сессию.

Правило udev разрешает активному локальному пользователю читать события клавиатуры
и мыши и создавать виртуальные устройства ввода. Это право действует для процессов
пользователя в целом. Добавлять себя в группу `input` или отключать SELinux не нужно.

## Как пользоваться

- **Левый Super + U** — включить / выключить режим Push-To-Talk.
- Когда PTT включён, удерживайте **нижнюю боковую кнопку мыши**, чтобы говорить.
  Отпускание снова выключает микрофоны.
- ЛКМ по значку рации переключает PTT; ПКМ открывает настройки.
- В настройках выберите готовую привязку или «Другое…», чтобы ввести свой evdev-код.

Боковая кнопка зарезервирована под PTT даже при выключенном режиме.
Для обычного действия кнопки при выключенном PTT задайте `reserve_talk = false`
в `~/.config/wayptt/config.toml`.
Super+U также виден Plasma: если это сочетание уже занято, смените его в WayPTT
или освободите в «Параметры системы → Клавиатура → Комбинации клавиш».
WayPTT получает нажатия через evdev; отдельный глобальный хоткей KDE не требуется.

## Проверка и решение проблем

```sh
~/.local/bin/wayptt check-config
~/.local/bin/wayptt status
systemctl --user status wayptt.service wayptt-tray.service
journalctl --user -u wayptt.service -u wayptt-tray.service -b --no-pager
```

В `status` поле `error` должно быть пустым, а `devices` — содержать ваши устройства.
Если значок скрыт, откройте настройки системного трея Plasma и разрешите постоянный
показ WayPTT. Waybar устанавливать не нужно.

При `Talk device unavailable` проверьте доступ к устройствам:

```sh
ls -l /dev/uinput /dev/input/event*
~/.local/bin/wayptt devices
```

Если udev ещё не выдал права, выйдите из сессии Plasma и войдите снова.
При подключении мыши отпустите все кнопки. Если у мыши нет боковой кнопки,
отредактируйте `talk = "KEY_F9"` в конфиге: демон перечитает его автоматически.
Для некоторых мышей нижняя боковая кнопка имеет код `BTN_EXTRA`.

При ошибке аудио выполните `pactl info` и убедитесь, что PipeWire-Pulse доступен
в вашей пользовательской сессии. В голосовом приложении включите обычную голосовую
активацию: собственные PTT/mute приложения работают независимо.
Если настройки не открываются после установки KDialog, выйдите и войдите в Plasma
или импортируйте окружение текущей сессии и перезапустите трей:

```sh
systemctl --user import-environment WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP
systemctl --user restart wayptt-tray.service
```

## Обновление и удаление

Из Git: `git pull`, затем повторно `bash scripts/install-fedora.sh`.
Из архива: скачайте новую версию и запустите тот же скрипт из её папки.

```sh
~/.local/bin/wayptt off
bash scripts/uninstall.sh
```

Конфиг сохраняется. Правило доступа и автозагрузка модуля удаляются отдельно,
если они больше не нужны:

```sh
sudo rm -f /etc/udev/rules.d/70-wayptt.rules /etc/modules-load.d/wayptt.conf
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=input
sudo udevadm trigger --subsystem-match=misc
```

Удаление правила не отзывает доступ у уже открытых процессов; завершите сессию.
Остановленный во время PTT сервис оставляет микрофоны выключенными. Включить
основной микрофон вручную: `pactl set-source-mute @DEFAULT_SOURCE@ 0`.

## Fedora Kinoite

Автоустановщик предназначен для Fedora с `dnf` и останавливается на OSTree-системах.
На Kinoite зависимости нужно установить на хост через `rpm-ostree install`
и перезагрузиться, затем вручную выполнить общую установку и настройку udev
из основного README. Запуск в Toolbox/Flatpak не заменяет доступ к устройствам
и графической сессии хоста; этот вариант автоматическими проверками не покрыт.

## Проверки версии 0.2.0

Проверены сборка в Fedora 45 / Python 3.15, автотесты выбора KDialog
для настроек, меню трея через отдельную D-Bus шину и установка в изолированную домашнюю
папку (системные команды при этой проверке подменены). CI также проверяет Python
3.11–3.15. Физическая мышь и микрофон при этих проверках не использовались.
Полный тест uinput требует доступа к создаваемым `/dev/input/event*`;
для него предварительно установите правило udev из проекта.

Документация: [KDialog](https://develop.kde.org/docs/administration/kdialog/),
[pulseaudio-utils в Fedora](https://packages.fedoraproject.org/pkgs/pulseaudio/pulseaudio-utils/).
