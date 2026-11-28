# Steam管理（steam_manager）

让 YUI 管理本地 Steam 客户端与游戏库的 N.E.K.O 插件（Windows），并充当**游戏助手**：读取所玩游戏画面、实时跟踪行为、提供建议，玩家可授权 YUI 接管键鼠代打。
v0.3.0 起新增 **Steam 账号/商店助手**：账户信息、好友列表、回复好友、查价格、查促销、打开任意游戏。
v0.4.1 起凭证改为 DPAPI 加密存储、不再自动探测浏览器 Cookie，并补齐重试、部分失败提示与 Unicode 输入。
v0.4.2 修复 64 位 `INPUT` 结构体尺寸、Win32 句柄签名、多显示器坐标、监控线程竞态、帧清理容错与无 TEMP 时的目录回退。
v0.4.3 按 AppID 打开改为全库扫描，凭证验证通过后才落盘，好友发送改为精确昵称/SteamID 匹配。
v0.4.4 子串匹配与无 Key 直发 SteamID 增加二次确认；凭证部分成功不再报整体失败；未安装游戏打开商店页前需确认。
v0.4.5 确认改为绑定候选的一次性 `confirm_token`，入口透传；布尔参数显式解析；好友部分失败时精确匹配也需确认；凭证模式拒绝 skip 冲突与未知值。
v0.4.6 接管绑定前台游戏窗口并拒绝浏览器/终端进程；确认码/授权码改为推送用户界面、工具结果不返回；civ6 运营锁期间可停车；`SendInput` 失败不报已输入；好友先取全量再过滤；无价格不显示免费；HTTP 重试受 20s 总预算约束；Cookie 校验落到真实资料页并含身份字段；发消息核对 `sessionid` 与发送方 SteamID。
v0.4.7 按自检清单补强：鼠标点击与按键也核对 `SendInput` 注入事件数，被 UIPI 拦截时返回 `INPUT_FAILED`；好友概要查询增加 20s 总预算，超出时保留部分结果并说明剩余人数；帧清理改为“保留最近 40 个帧文件且 120 秒内不删”，避免删掉视觉通道正在读取的截图。
v0.4.8 修复部分键鼠注入后的补偿抬起、好友概要缺失时的匹配误判，并让 HTTP 响应体分块读取严格遵守总时间预算；补齐关机全清帧文件的回归测试。
v0.4.9 补回测试侧 `patch_module_clock` fixture，修复 v0.4.6 总预算用例因 fixture 缺失导致的套件 1 error；产品代码无改动。
v0.4.10 按增量复审修：点击改用授权后实时前台窗口 rect（不再用授权时的旧坐标）；确认码推送只看 `submitted=True`，被拒不再谎报已推送；窗口/前台/画面检查全部通过后才消费授权码；监控线程 `start()` 返回是否真正启动，没起来不报已开启；窗口匹配枚举全部标题命中并先过滤浏览器/终端再取第一个；补 DPI 失败日志、缺 x/y 不再默认点 (0,0)、HTTP 私有 socket 属性取不到时退回读取后检查 deadline；好友候选/时间线/游戏名/商店名统一 `_untrusted` 定界；`plugin.toml` 与 `pyproject.toml` 版本改由测试同步校验。
v0.4.11 修市场验证失败：测试时钟改为只替换被测模块自己的 `time` 名字，不再全局篡改 stdlib `time.monotonic`；`patch_module_clock` fixture 仍保持原有调用方式。
v0.4.12 修复缺失坐标误点、空标题配置不生效、找不到游戏时回退前台窗口、浏览器打开失败误报、聊天响应无上限、Cookie 跨域重定向泄露风险与完整窗口矩形坐标偏差；DPI Awareness 改为首次真实截图/输入时延迟幂等设置。新增 `require_friend_confirm` 与 `game_process`，确认状态机拆分为 `confirmation.py`，入口改为查表分发。
v0.4.13 修复 v0.4.12 发布检查中 DPI 测试直接访问 Windows 专有 `ctypes.windll` 导致的 Linux 失败；Pillow 改为明确使用 N.E.K.O 宿主已提供的运行库，不再让 Ubuntu CI 将 Windows 插件依赖替换为 Linux 二进制，并移除已提交的平台相关 vendor。
v0.4.14 增量深审修复：截图与点击统一到客户区基准（BitBlt 用客户区屏幕原点、PrintWindow 加 `PW_CLIENTONLY`），窗口化游戏不再整体偏移；标题与 `game_process` 都为空时拒绝截图/监控；DPI 设置检查返回值，返回 0 时继续尝试下一个 API 且先设置再取窗口矩形；发送请求已出站但读响应断链归 `SEND_UNCERTAIN`，提示可能已送达、不要直接重试；`note_event` 不再预套 `_untrusted`，避免展示时叠两层定界符。
v0.4.15 增量深审（A707）修复：设置 DPI 前先查询现状，宿主已感知即算成功、不再打两条误导性警告；客户区宽或高为 0 时直接判“不可用”，不再用 `max(1, …)` 凑出 1×1 截图当成功；只配置 `game_process`（标题留空）时接管也能按进程名绑定目标窗口，标题与进程都为空返回 `WINDOW_TARGET_REQUIRED`；连接阶段断链的提示不再断言“已到达 Steam”，改说无法确认并提示先核实再重发；`tests/test_v0413_regression.py` 更名为 `test_v0414_regression.py`。
v0.4.16 复查补强：给 DPI 查询 API 补齐 ctypes 签名（HANDLE 是 64 位指针，缺签名会按默认 `c_int` 处理）；纯进程名匹配时跳过同进程的空标题与零客户区 helper 窗口，避免接管绑到看不见的副窗口。
v0.4.17 增量深审（A794）修复：纯进程名模式授权提示与确认码绑定改用「标题 or 进程名」，两者都空时先拒绝、不再推送空目标授权码；只配 `game_process`、标题键省略时不再套用默认文明6；纯进程名查找优先前台窗口、再取客户区面积最大者；DPI 尝试标志改为完成后置位，`SYSTEM_AWARE` 补混合 DPI 警告；`capture_window_bmp` 用 `try/finally` 释放 DC/位图并统一行数校验；`LOCALAPPDATA` 为空时不再拼出相对路径找运营锁。
v0.5.0 新增 **Steam 价格监控**：用户只要把游戏名发给 Neko，插件自动解析 AppID 并加入关注；后台按配置间隔查国区价格，降价或达到目标价时主动在对话通知。关注列表原子写入 `%LOCALAPPDATA%\N.E.K.O\steam_manager\price_watches.json`，事件推送成功才确认，失败下轮重试。
v0.5.1 按深审报告补强：单个游戏异常不再中断整轮（`AttributeError` 等也记录并继续）；civ6 运营锁期间价格检查与通知让位；配置热更新 `config_change` 立即生效；写盘失败回滚内存；损坏关注列表备份为 `.bak`；检查按 45s 预算与 0.12s 间隔节流，超出顺延下轮；补生命周期与回滚测试。
v0.5.2 增量复审修复：推送成功但 `acknowledge` 写盘失败时不再报“检查失败”，只提示可能重复提醒；`record_check` 异常也隔离；推送前再查一次 civ6 锁；读取关注列表失败时备份，备份失败则禁止写盘；`config_change` 同时热更新游戏窗口与好友确认配置；首轮检查延迟最多 5 秒，减少启动尖峰。

## 功能

### Steam 基础

| 工具 | 说明 |
|---|---|
| `steam_status` | 检测 Steam 安装路径与客户端是否运行 |
| `list_games` | 列出本地游戏库已安装游戏（名称/AppID/占用空间/状态），支持模糊过滤 |
| `launch_game` | 按名称或 AppID 启动已安装游戏（`steam.exe -applaunch`） |

### 账号 / 好友 / 商店（v0.3.0）

| 工具 | 说明 | 凭证 |
|---|---|---|
| `steam_account` | 读取账户信息（本地昵称+SteamID；配置 Key 后含在线状态/国家/资料页） | 可选 STEAM_API_KEY |
| `steam_friends` | 好友列表：昵称/SteamID/在线状态，支持昵称过滤 | 需要 STEAM_API_KEY |
| `steam_reply_friend` | 给好友发消息（steamcommunity 网页聊天，最长 500 字） | 需要 STEAM_API_KEY + steam_cookie.txt |
| `steam_game_price` | 查询游戏国区价格（现价/原价/折扣），名称或 AppID | 无需凭证 |
| `steam_price_watch` | 价格监控：`add` 只需游戏名（可选目标价）/ `list` / `remove` / `check`；后台降价主动通知 | 无需凭证 |
| `steam_promotions` | 查询商店当前特惠/促销游戏 | 无需凭证 |
| `steam_open_app` | 打开任意游戏/应用：已装启动、未装开商店页 | 无需凭证 |

### 游戏助手（v0.2.0）

| 工具 | 说明 |
|---|---|
| `game_capture` | 截取配置中的游戏窗口画面（被遮挡时 PrintWindow 直抓本体），返回窗口/进程/截图路径 |
| `watch_game` | 开启/关闭后台画面监控：周期性截帧，记录行为时间线 |
| `game_state_summary` | 汇总当前局面与近期行为，供 YUI 推理给出合理建议 |
| `take_control` | 玩家显式授权 YUI 接管键鼠（默认关闭，随时交还） |
| `game_action` | 接管状态下执行一次键鼠动作（点击/按键/输入文本） |

## 安装

1. 打开 N.E.K.O 客户端 → 插件中心
2. 搜索「Steam管理」，点击安装
3. 本机需已安装 Steam 客户端（常见路径 `C:\Program Files (x86)\Steam`）
4. （可选）账户/好友/回复功能：配置 `STEAM_API_KEY`（环境变量优先），或调用 `steam_credentials`
   手动粘贴 API Key / Cookie；凭证用 Windows DPAPI 加密保存在
   `%LOCALAPPDATA%\N.E.K.O\steam_manager`，不会写进插件源码目录，也不会自动读取浏览器 Cookie
   非 Windows 平台没有 DPAPI，凭证以 `0600` 权限的本地文件保存（无系统级密钥保护）。

## 游戏助手用法

- 用户：**帮我盯着这局游戏** → `watch_game(on=true)` 开启后台监控
- 用户：**现在什么局面，给点建议** → `game_state_summary()` + `game_capture()`，YUI 基于窗口与画面推理建议
- 用户：**你来帮我操作** → 确认画面在场后 `take_control(on=true)` 授权，`game_action` 点击/按键/输入
- 用户：**停止接管** → `take_control(on=false)` 立即交还

## 价格监控用法

- 用户：**帮我盯着 Hades 的价格** → `steam_price_watch(action="add", game="Hades")`
- 用户：**Hades 降到 50 块提醒我** → `steam_price_watch(action="add", game="Hades", target_price=50)`
- 用户：**我关注了哪些游戏价格** → `steam_price_watch(action="list")`
- 用户：**取消监控 Hades** → `steam_price_watch(action="remove", game="Hades")`
- 用户：**现在查一下价格** → `steam_price_watch(action="check")`

加入后，N.E.K.O 运行期间每 `price_watch_interval_minutes`（默认 10）分钟检查一次国区价格：

- 达到目标价优先提醒，同一目标只提醒一次；改目标价后重新生效
- 没有目标价时，现价低于上次检查价超过 0.005 元即视为降价；原价/折扣一并显示
- 一轮多个降价合并成一条通知；通知推送成功后清除待发事件，失败则下轮重试
- 名称匹配：纯数字按 AppID；名称先做精确匹配，可能匹配多个时返回候选并要求用 AppID 指定，不会擅自选错
- 商店没有价格数据（未发售/锁区/接口异常）时不产生降价事件，并记录错误供 `list` 查看
- 最多同时监控 50 个；`STEAM_MANAGER_DATA_DIR` 可覆盖数据目录

限制：Steam 商店接口没有 Webhook/推送，只能在 N.E.K.O 运行时轮询；客户端关闭期间不会检查，下次启动后继续。civ6 运营托管期间价格检查让位暂停，待发事件保留，运营结束后继续推送。配置开关/间隔修改会在 `config_change` 时立即重建轮询任务，`game_process` / `game_window_title` / `require_friend_confirm` 也一并热更新，不需要重启插件；首轮检查最多延迟 5 秒，减少启动尖峰。

## 账号关联说明

- 本插件**不需要、也不会登录你的 Steam 账号**；启动游戏复用本机 Steam 客户端的登录态
- 本地读取：库文件（`libraryfolders.vdf` / `appmanifest_*.acf`）与最近登录账号昵称/SteamID（`config/loginusers.vdf`）
- 在线能力：账户概要/好友列表走 Steam Web API（可选 Key）；回复好友走 steamcommunity 网页聊天（可选 cookie）
- 价格/促销走 Steam Store 公开 API，无需任何凭证
- 未下载到本机的游戏（仅购买未安装）不会出现在本地列表中，但可用 `steam_open_app` 打开商店页

## 安全说明

- 后台监控默认关闭，用户要求才开启；仅保留最近 40 个帧文件（PNG/BMP 混合），且 120 秒内不删，避免删掉视觉通道正在读取的截图
- 键鼠接管默认关闭，必须玩家显式授权；只作用于绑定的游戏窗口且每次操作前复核前台；浏览器/终端/资源管理器进程一律拒绝；找不到标题/进程匹配的游戏窗口时直接拒绝，不回退前台窗口；每步操作记入时间线
- 点击使用真实客户区 `GetClientRect` + `ClientToScreen` 坐标；DPI Awareness 不在 import 时修改，而是在首次真实截图/输入前延迟、幂等设置
- 只读取本地库元数据与屏幕画面；API Key / cookie 用 DPAPI 加密保存、日志与会话输出经过脱敏
- 不自动探测浏览器 Cookie；凭证只能由用户手动粘贴配置，验证通过后才落盘。Cookie 校验/发送请求只在允许的 Valve HTTPS 域名间重定向时保留 Cookie，跨域或降级 HTTP 会移除
- **凭证经过模型的风险属于宿主边界**：手动把 Key/Cookie 发给 YUI 时，凭证会经过宿主模型与对话链路；DPAPI 只保护落盘数据，并未消除这一风险。请仅在可信宿主/模型环境中配置，必要时及时轮换凭证
- 回复好友属于对外写操作，仅在用户明确要求时发送；精确昵称或 17 位 SteamID 匹配，纯数字不按子串猜人
- 昵称仅子串匹配、好友概要部分失败、或无 Key 直发 SteamID 时，插件把 6 位 `confirm_code` 推送到用户界面，用户读出后才能发送；`steam.require_friend_confirm=true` 可强制所有发送（含精确匹配）都确认；未安装游戏打开商店页前同样需要确认码
- 开启键鼠接管前，插件把 6 位 `grant_code` 推送到用户界面；工具结果不返回任何码，模型不能自行授权。接管绑定具体游戏窗口，窗口切走/最小化立即失效
- Steam 旧网页聊天接口的 401/403 诊断为 Cookie 失效，404/405/410 诊断为接口不可用/可能下线；本轮未做带真实凭证的实机聊天验证
- 打包排除：`pyproject.toml` 的 `[tool.neko.build] exclude_files` 明确排除 `steam_api_key.txt`、`steam_cookie.txt`、`*.tmp`
- 不修改任何 Steam 配置

## 依赖与降级

- Win32 窗口、截图与输入调用使用 Python 标准库 `ctypes`；**Pillow（导入名 `PIL`）由 N.E.K.O 宿主提供**，宿主 `pyproject.toml` 已声明 `pillow`，插件不再重复声明私有外部依赖
- Pillow 用于 GDI 像素的 PNG 编码、BMP→PNG 转换，以及超大截图缩放为 JPEG；不可用时 GDI 截图回退为标准库写入 BMP，BMP 转 PNG 失败会保留 BMP
- 插件面向 Windows，而官方发布检查在 Ubuntu 执行；因此不把平台相关的 `vendor/` 提交到仓库，避免 CI sync 将 Windows `.pyd` 替换为 Linux `.so` 后打入发布包
- 超大截图在无法使用 Pillow 缩图时不能生成视觉 `images` 条目，会记录警告；其他本地游戏库、价格等不依赖图像编码的功能不受影响

## 安装路径识别

1. 注册表 `HKCU\Software\Valve\Steam` → `SteamPath`
2. 兜底：`C:\Program Files (x86)\Steam`、`C:\Program Files\Steam`

## 配置

| 键 | 默认 | 说明 |
|---|---|---|
| `steam.game_window_title` | `civilization vi` | 游戏助手优先查找的窗口标题片段（不区分大小写）；键存在且留空时不做 PrintWindow 直抓，只截取进程匹配的前台窗口。只配 `game_process` 时本键可留空或省略，不会继续套用默认文明6 |
| `steam.game_process` | 空 | 可选的窗口进程名精确匹配（不区分大小写），如 `factorio.exe`；切换游戏时建议与标题一并修改。只填这一项（标题留空）时：接管会枚举该进程可见窗口并优先选前台；截图/监控只接受当前在前台的该进程窗口，后台时需先把游戏切到前台 |
| `steam.require_friend_confirm` | `false` | 设为 `true` 时，所有好友发送（含精确昵称/SteamID）都必须经过用户界面确认码 |
| `steam.price_watch_enabled` | `true` | 是否启用后台价格轮询；关闭后仍可 `list/remove` 管理已有列表；修改后 `config_change` 立即生效 |
| `steam.price_watch_interval_minutes` | `10` | 价格检查间隔（分钟），范围 2–1440；修改后立即重建轮询任务 |
| `STEAM_MANAGER_DATA_DIR` | `%LOCALAPPDATA%\N.E.K.O\steam_manager` | 凭证加密存储目录覆盖 |
| `STEAM_API_KEY` | 无 | 环境变量优先于本地配置文件 |

切换到其他游戏的配置示例：

```toml
[steam]
game_window_title = "factorio"
game_process = "factorio.exe"
```

完整注释见 `config.example.toml`。

## 开发与构建

```bash
# 测试（插件已挂载进 N.E.K.O 时）
python -m pytest plugin/plugins/steam_manager/tests/ -q
# 本地克隆（目录名不是 steam_manager）
set NEKO_SOURCE_ROOT=C:\path\to\N.E.K.O
python -m pytest tests -q
# 发布前检查
python -m plugin.neko_plugin_cli.cli check -r steam_manager
# 检查私有外部依赖同步；当前为空，Pillow 由宿主提供
python -m plugin.neko_plugin_cli.cli sync steam_manager --clean
# 构建插件包
python -m plugin.neko_plugin_cli.cli build steam_manager
```

### v0.4.12 本地验证结果

- 在隔离的官方宿主挂载副本中运行完整测试：**147 passed in 2.69s**，其中包含真实 `build_plugin` 打包与凭证排除用例
- `ruff check . --exclude .venv`：**All checks passed**；`git diff --check`：通过
- 官方 `check -r steam_manager`：**check --release passed**，版本 `0.4.12`，测试通过，payload hash 校验通过；隔离挂载副本没有独立 Git 仓库，因此检查器给出对应提示
- 官方 `build steam_manager`：**built=1, failed=0**；另行读取构建包确认两个清单版本均为 `0.4.12`、包含 `vendor/` 中的 Pillow，且不含 API Key、Cookie、`.tmp`、`.git` 或 `.venv` 文件（**该结论已被 v0.4.13 撤销**：`vendor/` 已移除，Pillow 改由 N.E.K.O 宿主提供，发布包不再包含平台相关二进制）
- 未使用真实 Steam 凭证做旧网页聊天实机验证；相关 HTTP 状态码分支由模拟回归测试覆盖

### v0.4.13 发布失败复现与修复验证

- 在 WSL Linux 中对失败提交 `b9ccec6` 实际执行 sync 后，release check 复现为 **1 failed, 145 passed, 1 skipped**：唯一失败是 DPI 测试访问 Linux 不存在的 `ctypes.windll`
- 修复后 Windows 完整测试：**148 passed in 1.59s**；Linux 完整测试：**147 passed, 1 skipped in 0.88s**（既有非 Windows 跳过项）
- 两端官方 sync 均为 **no external dependencies to sync**；官方 `check -r steam_manager` 均通过，版本 `0.4.13`、测试通过、payload hash 校验通过
- 两端官方 `build steam_manager` 均为 **built=1, failed=0**；两个构建包均为 24 个文件，不含私有 vendor、`.pyd`、`.so`、API Key、Cookie、`.tmp`、`.git` 或 `.venv`
- `ruff check . --exclude .venv`：**All checks passed**；`git diff --check`：通过

### v0.4.14 增量深审修复（A694）

- 截图与点击统一到客户区基准：BitBlt 取 `GetClientRect + ClientToScreen` 的屏幕原点，PrintWindow 改用 `PW_CLIENTONLY`；窗口化游戏不再整体偏移，输出尺寸也按客户区计算
- 标题与 `game_process` 都为空时拒绝截图与监控（`WINDOW_TARGET_REQUIRED`），不再把任意前台窗口（含聊天/密码管理器）发给模型
- DPI：`SetProcessDpiAwarenessContext` / `SetProcessDPIAware` 返回 0 不再当成成功，逐个 API 继续尝试；取窗口矩形与查找窗口前先设置，首帧不再按旧缩放换算
- 发送歧义：请求已出站但读响应阶段断链（`TimeoutError` / `ConnectionResetError` / `http.client.HTTPException`）归 `SteamSendUncertain`，输出 `SEND_UNCERTAIN` 并提示可能已送达、不要直接重试
- `note_event` 不再预先套 `_untrusted`，避免 `game_state_summary` 展示时叠出两层定界符
- Windows 完整测试：**158 passed in 8.06s**；`ruff check . --exclude .venv`：**All checks passed**
- 未在真实 Steam 客户端与真实游戏窗口上复跑截图/点击；客户区换算与拒绝分支由离线回归覆盖

### v0.4.15 增量深审修复（A707）

- DPI 已感知被误判：宿主进程本来已 DPI 感知时两个 Set API 都返回 0，旧实现记 `/warning` 说“没有可用的 API”。现先查 `GetThreadDpiAwarenessContext` + `GetAwarenessFromDpiAwarenessContext`（缺失时退回 `IsProcessDPIAware`），已感知直接算成功，不再调 Set、不再报警告
- 零尺寸客户区：`_client_screen_rect` 去掉 `max(1, …)` 兜底，宽或高 ≤0 直接返回 `None`，截图/点击走已有“客户区不可用”拒绝分支，不再产出一张 1×1 空白 PNG 当成功
- 纯进程名接管：`control.find_window_by_title` 支持“标题空 + 进程名”匹配可见窗口（仍过 `is_game_like` 黑名单）；`take_control` 不再因标题为空直接 `NO_WINDOW`，标题与进程都为空时明确返回 `WINDOW_TARGET_REQUIRED`，找不到目标仍然拒绝、不回退前台窗口
- 发送歧义文案：`urllib` 无法区分“连接阶段超时/重置”和“已出站后断链”，仍按最保守的 `SteamSendUncertain` 处理（不自动重发），但文案改说“无法确认是否送达，请先核实”，不再断言请求已到达 Steam
- 测试文件归位：`tests/test_v0413_regression.py` → `tests/test_v0414_regression.py`（内容本就是 v0.4.14 的回归）
- Windows 完整测试：**172 passed in 9.23s**（新增 `tests/test_v0415_regression.py` 14 项）；`ruff check .`：**All checks passed**
- 仍未在真实 Steam 客户端、真实游戏窗口与真实 Steam 聊天接口上复跑；本机没有游戏窗口，DPI 查询、进程名匹配、零尺寸拒绝与发送文案均由 monkeypatch 离线用例覆盖，不代表实机验证通过

### v0.4.16 联锁复查补强（A707 收口）

- ctypes 签名：`GetThreadDpiAwarenessContext` / `GetAwarenessFromDpiAwarenessContext` / `IsProcessDPIAware` 在 `_configure_win32` 里显式声明（HANDLE 用 `c_void_p`），避免 64 位下按默认 `c_int` 处理；老系统缺函数时用 `getattr` 跳过
- 纯进程名匹配过滤：`find_window_by_title("" , process)` 跳过同进程的**空标题**窗口与**零客户区**窗口（启动器/输入法/隐藏 helper 常排在主窗口前面），只在标题模式之外生效，标题模式行为不变
- 真机（本机 Windows user32，非伪造）验证：宿主已 `SetProcessDPIAware` 后 `_is_dpi_aware()` 返回 True、`_ensure_dpi_awareness()` 返回 True 且 **0 次 Set 调用、0 条 warning**；`find_window_by_title("", "N.E.K.O.exe")` 命中真实窗口 `198240`（'Project N.E.K.O.'，客户区 2561×1601），黑名单 `explorer.exe` 与空标题窗口均被跳过；`find_window_by_title("", "")` 返回 None；`window_client_to_screen(500,500)` 得 `(1281, 801)`
- Windows 完整测试：**172 passed in 4.09s**；`ruff check .`：**All checks passed**；官方 `check -r steam_manager` 通过
- 仍未在真实 Steam 客户端 / 真实游戏 / 真实聊天接口上验证；上述真机结论只覆盖 Win32 窗口与 DPI 分支

### v0.4.17 增量深审修复（A794）

- 空标题授权：`take_control` 先用「标题 or 进程名」组成可读目标；两者都空时直接 `WINDOW_TARGET_REQUIRED`，不再先推送「允许 YUI 接管「」」；授权码签发、两段校验与最终消费都绑定同一目标
- 只配进程名：`game_window_title` 键省略且 `game_process` 非空时，`on_startup` 不再保留默认 `civilization vi`；`config.example.toml` 与 README 同步说明“截图/监控要求目标在前台，只有接管会枚举”
- 候选窗口顺序：纯进程名查找收齐所有通过 `is_game_like` 的候选，先取前台窗口，前台不匹配再取客户区面积最大者，避免同进程启动器/设置窗排在主窗口前
- DPI 并发：`_DPI_AWARENESS_ATTEMPTED` 从“进锁先置位”改为 `finally` 完成后置位，避免第二个线程读到 True 却拿到旧的 `_DPI_AWARE=False`；`SYSTEM_AWARE(=1)` 保留已感知判定，但补一条混合 DPI 副屏坐标警告
- GDI 清理：`capture_window_bmp` 的 BitBlt/GetDIBits 路径改用 `try/finally` 释放 DC 与位图，`create_string_buffer` 内存不足时不再泄漏句柄；行数判断与 PrintWindow 统一为 `copied == height`
- 路径兜底：`_civ6_ops_yield` 先检查 `LOCALAPPDATA` 是否为空，避免拼出相对路径去当前目录误找 `civ6_ops_active`
- 版本漂移：`__init__.py` docstring、`plugin.toml`、`pyproject.toml` 统一到 `0.4.17`
- Windows 完整测试：**182 passed in 4.34s**（新增 `tests/test_v0417_regression.py` 10 项）；`ruff check . --exclude .venv`：**All checks passed**
- 官方 `check -r steam_manager`：**passed**，`version=0.4.17`，`payload_hash_verified=True`，测试随检查通过
- 仍未在真实 Steam 客户端 / 真实游戏窗口上复跑截图、点击与接管；本次结论来自源码核对与离线回归，不代表实机验证通过
