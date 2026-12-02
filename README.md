# 侧键宏 · SideKey Win

把鼠标**两个侧键组合成一个按键**（默认 = **Win**），也可以给单个侧键单独设置动作。
独立 Windows 桌面程序：Python + Tkinter + pynput，不依赖 AutoHotkey、不装驱动、不写注册表。

![界面预览](docs/preview.png)

## 特性

- **多套预设**：新建 / 删除（两步确认）/ 切换当前生效
- 每个预设可选两个侧键（X1 / X2 / 滚轮中键 / 左键 / 右键）
- **两键组合**：两个侧键同时按住时触发；可设「按住不放」，Win 可继续接 Win+R / Win+E
- **单键动作**：只按一个侧键时触发，判定窗口可调（默认 160 ms）
- **按键录制**：全局捕获下一个键或组合键（Esc 取消，10 秒超时），也可手动输入
- 总开关即时暂停；引擎状态、配置路径、旧版脚本冲突提醒都在界面里
- 单实例运行；关闭窗口即退出并释放按住键，最小化继续后台运行

## 运行环境

- Windows 10 / 11
- Python 3.10+（64 位，安装时勾选 *Add Python to PATH*）
- [pynput](https://github.com/moses-palmer/pynput)（安装脚本会自动装到独立 venv）

## 安装

### 方式一：一键脚本（推荐）

```powershell
git clone https://github.com/banana770/sidekey-win.git
cd sidekey-win
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

脚本会：

1. 复制程序到 `%LOCALAPPDATA%\SideKeyWin`
2. 创建独立 venv 并安装 `pynput`
3. 在桌面创建「侧键Win」快捷方式（无黑窗启动）

### 方式二：手动运行

```powershell
pip install -r requirements.txt
pythonw sidekey_app.pyw
```

## 使用

1. 双击桌面「侧键Win」
2. 默认预设 `侧键 Win` 已配置好：**X1 + X2 同时按住 = 按住 Win**，松开任一键释放
3. 左侧「＋ 新建」加预设；选中预设后：
   - 「两键组合」→ 点「录制按键」，按下要绑定的键/组合键
   - 「单键动作」→ 分别给只按 X1 / 只按 X2 设置动作（可选）
   - 勾选「按住不放」可让按键保持到松开
4. 删除预设：点「×」变红后再点一次（10 秒内有效）
5. 右上角「启用」可随时暂停

## 配置

配置保存在：

```
%APPDATA%\SideKeyWin\config.json
```

删除该文件会恢复默认配置（只保留 `侧键 Win` 预设）。

## 说明与限制

- 侧键原本的「后退 / 前进」仍会由系统/鼠标驱动发送，本程序只额外发送配置的按键；不会拦截系统事件
- 需要 Python 环境（安装脚本已把它藏进 venv；快捷方式不依赖全局包）
- 只支持 Windows（pynput 的全局钩子 + Tkinter）
- 关闭本程序后宏即停止；不写注册表、不安装驱动
- 如果系统里还有旧版 `win_key.py` 在运行，界面会出现黄色提醒并可一键结束，避免重复发送 Win

## 项目结构

```
sidekey_app.pyw      # Tkinter 界面 / 预设编辑 / 录制 / 配置
sidekey_core.py      # pynput 全局钩子、组合键状态机、按键注入
icon.ico             # 应用与快捷方式图标
install.ps1          # 安装：复制 + venv + 桌面快捷方式
uninstall.ps1        # 卸载程序与快捷方式
docs/preview.png     # 界面截图
```

## English

A standalone Windows app that turns the two mouse side buttons into a single key
(default: **Win**). Multiple presets, per-button actions, key capture, hold mode.
Built with Python, Tkinter and pynput. See `install.ps1` for the one-command setup.

## License

[MIT](LICENSE)
