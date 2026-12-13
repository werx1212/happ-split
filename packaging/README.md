# Пакеты Happ Split

При теге `v*` CI (`.github/workflows/build.yml`) собирает:

| Что | Где | Как собирается |
|---|---|---|
| `happsplit_<v>_all.deb` | релиз | `linux/build-deb.sh` |
| `happsplit-<v>-1.noarch.rpm` | релиз | `linux/build-rpm.sh` (проверка установки в контейнере Fedora) |
| PKGBUILD, .SRCINFO, happsplit.install | артефакт `manifests/aur` | `packaging/make_manifests.py` из архива релиза (проверка `makepkg` и `pacman -U` в контейнере Arch) |
| Cask `happ-split.rb` | артефакт `manifests/homebrew` | из `.dmg` (arm64 и Intel) |
| Манифесты winget `werx1212.HappSplit` и `werx1212.HappSplit.Lite` | артефакт `manifests/winget` | из `HappSplit-Full-win64.zip` и `HappSplit-Lite-win64.zip` (сборка папкой; обновляет winget) |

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

### Как подключить (один раз, всё делается на вашей стороне)

**AUR**
1. Создайте ключ только для AUR: `ssh-keygen -t ed25519 -f ~/.ssh/aur -C aur-happsplit -N ""`.
2. Зарегистрируйтесь на https://aur.archlinux.org/register и вставьте в профиль (*My Account → SSH Public Key*)
   содержимое `~/.ssh/aur.pub`.
3. `gh secret set AUR_SSH_KEY -R werx1212/happ-split < ~/.ssh/aur`
   Имя пакета `happsplit` в AUR свободно; первый релиз после этого создаст его.

**Homebrew**
1. `gh repo create werx1212/homebrew-tap --public -d "Homebrew tap for Happ Split"`
2. Токен: https://github.com/settings/personal-access-tokens/new — *Only select repositories* →
   `werx1212/homebrew-tap`, *Contents: Read and write*.
3. `gh secret set HOMEBREW_TAP_TOKEN -R werx1212/happ-split` (вставить токен).
   Ставят потом так: `brew install --cask werx1212/tap/happ-split`.

**winget**
1. Токен: https://github.com/settings/tokens/new — классический, право `public_repo`.
2. `gh secret set WINGET_TOKEN -R werx1212/happ-split` (вставить токен).
   При релизе `wingetcreate` делает форк `microsoft/winget-pkgs` в вашем аккаунте и открывает два PR
   (Full и Lite). Первые PR проверяют модераторы Microsoft, обычно 1–3 дня; антивирусная проверка
   может придраться к драйверу WinDivert в Full.

Проверить, что всё подхватилось: следующий тег `v*` — в задачах `publish-*` не будет строки «пропуск».

Почему свой tap, а не официальный `homebrew/cask`: туда с сентября 2026 не принимают приложения без
нотаризации Apple, а Happ Split подписан ad-hoc. Cask снимает карантин после установки (как и само
автообновление), иначе macOS не даст открыть программу.

Собрать манифесты вручную из скачанного релиза:

```bash
python3 packaging/make_manifests.py 1.4.0 ~/Загрузки/happsplit-1.4.0 out
```
