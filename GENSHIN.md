# Genshin 定制版

本 Fork 保留上游的游戏逻辑、识别素材、依赖和许可证，仅定制应用标识与发布流程。

- 应用标题、应用日志、Python 主线程和工作线程名称统一为 `Genshin`。
- Windows 上同时设置 Python 线程的原生描述及任务栏应用标识。
- 便携包通过 `Genshin.cmd` 启动，实际 GUI Python 进程的文件名为 `Genshin.exe`。保留原启动脚本的管理员权限处理和参数传递。
- 第三方原生库自行创建的线程、Python/Qt 的库文件和许可证署名保留原样。改名不提供隐藏、规避检测或防封保证。
- 游戏可执行文件名、窗口类名、识别逻辑及游戏名称不修改。

## 下载和更新

从本仓库的 Releases 下载 `Genshin-*.zip`，解压到独立目录后运行 `Genshin.cmd`。保留完整目录结构。China 与 Global 延续上游配置名称，均属于本 Fork 的离线便携包。

更新统一下载本仓库的新包；便携包禁用在线源码更新和上游启动器自更新，避免覆盖定制。需要迁移设置时，先退出旧版，再复制原 `data/apps/Genshin/working/configs` 目录中的个人配置；不要把账号配置提交到 Git。

## 自动化

`Genshin Release` 每小时检查一次上游正式 Release，也支持手动运行。

1. 合并对应上游标签，保留本 Fork 的工作流目录，不自动解决源码合并冲突。
2. 重新应用并检查改名规则，运行定制测试和上游测试。
3. 使用固定版本的上游 PyAppify 打包器，从已检查的本地源码构建。
4. 在生成包中验证实际 Python 进程名、Python 线程名和 Windows 原生线程描述，生成 SHA-256 校验文件。
5. 仅构建与校验成功后推送源码、创建独立标签并发布 Release。定制标签形如 `Genshin-v3.8.18.1`，末位为定制规则修订号，不覆盖上游已有标签。

出现合并冲突、上游配置结构改变、测试失败、依赖下载失败或编译失败时，工作流停止，不发布半成品。GitHub 的定时调度可能延迟，长期没有仓库活动时也可能停用；可在 Actions 页面手动运行。

## 维护

改名规则位于 `.github/genshin/customize.py`，运行时标识位于 `genshin_identity.py`。调整定制规则后增加 `REVISION`，再手动运行工作流。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s .github/genshin -p "test_*.py" -v
.\.venv\Scripts\python.exe .github/genshin/customize.py apply
```

许可证和上游作者署名见原始 `LICENSE.txt` 及项目文件。构建验证不等同于真实游戏内运行验证。
