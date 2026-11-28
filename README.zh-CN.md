# Unreal Editor MCP

Windows 上用于发现、验证和选择 Unreal Editor MCP 提供方的连接工具。传入自己的 `.uproject`，核对引擎、编辑器进程和服务端点，再按实际工具选择能力。先安装自己的 UE 和所需提供方。

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
& $python scripts/discover.py --project 'C:\path\to\YourGame.uproject'
& $python scripts/connect.py --project 'C:\path\to\YourGame.uproject' --capability editor --dry-run --no-register --json
```

从只读预检开始。存在多个提供方时显式指定。执行插件启用或客户端登记前核对工程和配置。鉴权提供方使用它支持的令牌文件，凭据留在本机。工具源码不附带 UE、第三方插件和个人实测材料。

[English README](README.md)

## 公开预览版支持矩阵

| 环境 | 已验证范围 |
| --- | --- |
| 单台 Windows x64 工作站，UE 5.8.4，Python 3.14.7 | 对已安装提供方执行回环地址只读工具发现 |
| Windows 托管 CI，Python 3.11，未安装 Unreal Engine | Python 检查和分发包检查 |

尚未验证提供方特定的写入操作、其他引擎版本或独立 UE 工作站。
