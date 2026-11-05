# Изменения

## 0.2.0 — Fedora KDE Plasma

- Поддерживаемая библиотека трея `dbus-fast` вместо `dbus-next`, совместимость
  с Python 3.15 в Fedora 45.
- Родные диалоги KDialog для меню и изменения привязок, включая свой evdev-код.
- В KDE KDialog выбирается первым; wofi/rofi продолжают работать в Hyprland.
- `scripts/install-fedora.sh`: зависимости dnf, uinput/udev и запуск сервисов
  с автозапуском в графической сессии Plasma. Конфиг при обновлении сохраняется.
- Простая инструкция установки и диагностики: [docs/fedora.md](docs/fedora.md).
- Проверки диалогов KDE и регрессий wofi/rofi; CI в контейнере Fedora.

## 0.1.0

- Системный PTT через evdev/uinput и PipeWire-Pulse/PulseAudio.
- Пользовательский демон systemd, трей и необязательная интеграция Waybar.
