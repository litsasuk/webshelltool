# WebShell Manager

PySide6 桌面工具，用于本地授权环境中的 WebShell 资产管理、虚拟终端、远程文件管理、
数据库操作、WebShell 生成与请求数据包自定义。

> 本项目仅用于自己拥有或已获得明确授权的目标。请勿用于未授权访问。

## 功能

| 模块 | 说明 |
| --- | --- |
| 资源管理 | 添加 / 编辑 / 删除资产；多关键词搜索；真实连通性检测（随机标记校验），无密码资产使用模拟状态；连接后自动探测远端系统 |
| 虚拟终端 | 多标签会话；命令直传与 eval 两种模式自动选择；支持 `cd` / `pwd` / `clear` / `help` / `exit`、命令历史与延迟显示 |
| 文件管理 | 远程目录树（Windows 盘符 / POSIX 根目录）、UTF-8/GBK 预览与在线编辑、分块上传下载、删除；下载使用 `.part` 临时文件原子落盘 |
| 数据库管理 | 通过 mysql / psql / sqlcmd 客户端访问 MySQL、PostgreSQL、SQL Server；浏览数据库与数据表；SQL 编辑器与结果表格 |
| WebShell 生成 | PHP / JSP；Payload 模板可编辑与新增；GET/POST/JSON/COOKIE/RAW/JWT 六种通信方式；请求加密链与响应伪装 |
| 数据包自定义 | 请求头预设与自定义头、GET / 请求体诱饵参数、随机填充值、Snowflake `attachmentid`、请求间隔与后台心跳 |
| 设置 | HTTP 代理（如 Burp Suite）、本地日志级别 / 轮转 / 保留天数、深色 / 浅色主题 |

### 通信与加密

- **明文一句话**：支持命令直传型（`system($_POST['pass'])`）与 eval 型，客户端先尝试
  命令模式，失败后回退 eval 模式。
- **生成的 Shell**：支持 6 种通信方式；请求加密链按配置顺序应用，服务端按相反顺序解密。
- **加密算法**：AES-CBC、AES-256-GCM、XOR。
- **编码方式**：Base64（可自定义 64 字符表）、Base64URL、Base36、Hex。
- **响应伪装**：外层为伪造 ZIP 头 + gzip + ZIP 结束记录；内层 raw deflate 固定从偏移
  137 开始，无标记、无长度，后缀随机填充；客户端自动识别并解码。
- 空 Payload 直接返回 403。

## 目录结构

```text
main.py                    应用入口
domain/                    数据模型、枚举、配置常量、尺寸格式化、Shell 工具
runtime/                   进程级运行时状态：请求头档案、代理地址、限速与心跳
repositories/              SQLite 资产库与 QSettings 配置持久化
clients/                   统一 WebShell 客户端、加密链、响应解码
services/                  资产、终端、文件、数据库、生成器、数据包、设置、日志
ui/                        PySide6 页面与通用组件
  tasks.py                 后台任务执行器（线程池 + 请求序号回调）
  widgets.py               状态点、统计卡、Toast、会话标签、表单辅助等
resources/templates/       PHP / JSP Payload 与加密片段
resources/app.ico          应用图标（打包用）
var/                       运行时数据库与日志（不纳入版本控制）
data/                      旧版数据目录，仅用于迁移兼容（不纳入版本控制）
env/                       本地虚拟环境（不纳入版本控制）
release/                   打包输出：WebShellManager.exe + resources
update.bat                 推送到 GitHub 的脚本
build_exe.bat              打包 exe 的脚本
```

## 环境与启动

要求 Python 3.10+（使用了 `X | None` 类型写法与 `dataclass(slots=True)`）。

```bash
python -m venv env
# Windows
env\Scripts\activate
pip install -r requirements.txt
python main.py
```

依赖：`PySide6-Essentials`、`httpx`、`cryptography`。

## 数据位置

- 资产数据库：`var/webshelltool.db`，可通过环境变量 `WEBSHELLTOOL_DB` 覆盖。
- 运行日志：`var/logs/webshelltool.log`，可在设置页修改路径、级别与保留天数。
- 界面与数据包配置：QSettings（Windows 下位于注册表 `webshelltool\WebShell Manager`）。

资产连接密码以明文保存在本地 SQLite 中，仅适用于本机授权测试环境；代理密码只保留在
当前会话内存中。日志不会记录连接密码、代理密码或加密密钥。

## 模板

`resources/templates` 下的文件分两类：

- **Payload 模板**：`simple.php` / `simple.jsp`、`spl_autoload_register1.php`。生成器会
  列出这些文件，支持在界面中编辑并保存，或新增自定义模板。
- **加密片段**：`AES-CBC.*`、`AES-256-GCM.*`、`xor.*`、`base64.*`、`base64url.*`、
  `base36.*`、`hex.*`。按加密链自动拼接到生成的 Shell 中。

新增自定义模板时名称不能与加密片段冲突，也不能包含 `<>:"/\|?*` 等字符。

## 打包为 exe

```bat
build_exe.bat
```

脚本使用 PyInstaller 生成单文件 `release\WebShellManager.exe`（含应用图标与模板副本），
并把模板另复制一份到 `release\resources\templates` 便于查看。exe 可以单独分发：
首次启动会在 exe 同目录创建 `var\webshelltool.db` 与日志，并把内置模板释放到
`resources\templates`，之后可直接编辑或新增模板。PyInstaller 仅用于打包，未列入运行依赖。

## 截图

![image-20261209181216190](https://img2024.cnblogs.com/blog/3467806/202612/3467806-20261209181219004-2007158547.png)

![image-20261209181311048](https://img2024.cnblogs.com/blog/3467806/202612/3467806-20261209181313702-326004581.png)

![image-20261209181332789](https://img2024.cnblogs.com/blog/3467806/202612/3467806-20261209181354676-1181217976.png)

![image-20261209181349564](https://img2024.cnblogs.com/blog/3467806/202612/3467806-20261209181351853-429300767.png)

![image-20261209181409449](https://img2024.cnblogs.com/blog/3467806/202612/3467806-20261209181418561-1876288840.png)

![image-20261209181416294](https://img2024.cnblogs.com/blog/3467806/202612/3467806-20261209181420206-758018479.png)

![image-20261209181424900](https://img2024.cnblogs.com/blog/3467806/202612/3467806-20261209181427205-81400272.png)
