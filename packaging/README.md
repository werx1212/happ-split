# Пакеты Happ Split

При теге `v*` CI (`.github/workflows/build.yml`) собирает:

| Что | Где | Как собирается |
|---|---|---|
| `happsplit_<v>_all.deb` | релиз | `linux/build-deb.sh` |
| `happsplit-<v>-1.noarch.rpm` | релиз | `linux/build-rpm.sh` (проверка установки в контейнере Fedora) |
| PKGBUILD, .SRCINFO, happsplit.install | артефакт `manifests/aur` | `packaging/make_manifests.py` из архива релиза (проверка `makepkg` и `pacman -U` в контейнере Arch) |
| Cask `happ-split.rb` | артефакт `manifests/homebrew` | из `.dmg` (arm64 и Intel) |
| Манифесты winget `werx1212.HappSplit` и `werx1212.HappSplit.Lite` | артефакт `manifests/winget` | из `HappSplit-Full.exe` и `HappSplit-Lite.exe` |

Файлы раскладывает один скрипт `linux/pkg/stage.sh` для всех трёх форматов Linux, действия при установке
и удалении — `linux/pkg/hooks.sh`. В пакетах `.rpm` и AUR лежит метка `/usr/local/lib/happsplit/packaged`:
программа тогда не обновляет себя сама, это делает менеджер пакетов. `.deb`, Windows и macOS по-прежнему
обновляются сами (с проверкой подписи), в cask стоит `auto_updates true`.

На системах без `dpkg-divert` (Fedora, Arch) обёртки программ ставятся без него: настоящий файл
переименовывается в `<путь>.happsplit-real`, запись — в `/var/lib/happsplit/diverts.json`.

## Публикация

Публикуют отдельные задания `publish-*`. Каждое работает, только если задан его секрет репозитория;
без секрета оно пишет «пропуск», а манифесты остаются в артефакте `manifests`.

| Куда | Секрет | Что нужно один раз |
|---|---|---|
| AUR, пакет `happsplit` | `AUR_SSH_KEY` — закрытый SSH-ключ | аккаунт на aur.archlinux.org с этим открытым ключом; первый push создаёт пакет |
| Homebrew, tap `werx1212/homebrew-tap` | `HOMEBREW_TAP_TOKEN` — токен GitHub с правом записи в этот репозиторий | создать публичный репозиторий `werx1212/homebrew-tap` |
| winget, `microsoft/winget-pkgs` | `WINGET_TOKEN` — классический токен GitHub (`public_repo`) | ничего: `wingetcreate` делает форк и открывает PR, первый раз его проверяют вручную |

Почему свой tap, а не официальный `homebrew/cask`: туда с сентября 2026 не принимают приложения без
нотаризации Apple, а Happ Split подписан ad-hoc. Cask снимает карантин после установки (как и само
автообновление), иначе macOS не даст открыть программу.

Собрать манифесты вручную из скачанного релиза:

```bash
python3 packaging/make_manifests.py 1.4.0 ~/Загрузки/happsplit-1.4.0 out
```
