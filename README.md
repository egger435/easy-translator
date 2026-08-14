# Easy Translator

Easy Translator 是一个常驻 Windows 系统托盘的划词翻译与单词学习工具。选中文字后按全局热键即可在光标附近查看流式译文；没有选中文本时，同一热键会打开手动输入窗口。

## 功能

- 全局热键划词翻译，默认 `Ctrl + Alt + T`
- 无选中文本时打开动态高度输入窗口
- 中英文方向自动识别，也支持固定目标语言
- 大模型流式输出；不支持流式的服务自动降级
- 原文、译文独立圆角区域，长文本分别滚动
- 英文单词悬停高亮与二级菜单
- 自动难词捕获、按需单词翻译和词典原形查询
- 本地单词本、释义更新和删除
- 开机自启动与最多 10 词的强制学习测验
- 深色、浅色主题
- 系统托盘中的单词表、设置、关于和退出入口

## 运行环境

- Windows 10 / 11
- Python 3.10 或更高版本
- 一个支持 OpenAI Chat Completions 协议的模型 API

项目使用 Windows `RegisterHotKey`、剪贴板和注册表接口，目前不支持 macOS 或 Linux。

## 快速开始

### 1. 创建环境并安装依赖

在项目根目录打开 PowerShell：

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

如果 PowerShell 禁止执行激活脚本，也可以直接使用虚拟环境中的 Python：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. 配置模型 API

编辑根目录下的 `config.json`，至少填写 API 地址、API Key 和模型名称：

```json
{
  "hotkey": "ctrl+alt+t",
  "theme": "dark",
  "auto_start": true,
  "startup_review": true,
  "api": {
    "base_url": "https://api.example.com",
    "api_key": "YOUR_API_KEY",
    "model": "your-model-name",
    "timeout": 10
  },
  "translation": {
    "target_language": "auto",
    "auto_difficult_words": true,
    "system_prompt": "你是一名专业翻译，请准确翻译并且只输出译文。"
  }
}
```

`config.json` 不存在时，程序会自动生成默认文件。

> `config.json` 会以明文保存 API Key。不要将含有真实密钥的配置提交到公开仓库、发送给他人或放入截图。

### 3. 启动

```powershell
python main.py
```

手动启动程序后会先显示“关于”窗口，关闭后程序继续常驻系统托盘。双击托盘图标打开单词表，右键托盘图标可以打开单词表、设置、关于或退出程序。Windows 自启动和设置保存后的自动重启不会重复弹出“关于”。

## 使用方式

### 翻译选中文本

1. 在浏览器、编辑器、Office 或其他应用中选中文本。
2. 按 `Ctrl + Alt + T`。
3. 气泡会先显示语言方向，随后流式显示译文和原文。

程序会短暂使用剪贴板模拟复制，并在读取后恢复原有文本剪贴板内容。

### 手动输入翻译

1. 在没有选中文本时按 `Ctrl + Alt + T`。
2. 在光标附近的窗口中输入文本。
3. 按 `Ctrl + Enter` 翻译，或按 `Esc` 关闭。

手动输入模式始终自动检测主要语言。

### 单词菜单

- 将鼠标悬停在原文或译文中的英文单词上，菜单会显示在该词上方。
- 已捕获的难词会直接显示中文释义。
- 普通单词可点击“翻译”单独请求释义。
- 点击 `add` 将词典原形和释义加入单词本。
- 自动难词捕获关闭后，所有英文单词仍然可以悬停和手动翻译。

### 单词本

从托盘菜单打开“单词表”。单词表显示：

- 单词
- 中文释义
- 添加日期（精确到天）

选中一行或多行后可以删除。数据保存在根目录的 `wordbook.json` 中。

### 开机单词测验

启用“自启动”后，程序会注册当前用户级开机启动；同时启用“开机自测”时，登录 Windows 后会从单词本抽取最多 10 个单词：

- 最多 5 个中文提示拼写题，提供首字母和字母数
- 其余为英文单词认识判断题
- 两种题型都允许选择“不会”查看答案
- 被抽中次数较少的单词以后更容易被选中

完成全部题目前不能关闭测验或退出程序；有急事时可以将测验收起为较小的置顶窗口。单词本为空时不会开始测验。

## 设置

右键托盘图标并选择“设置”，可以修改：


| 设置项   | 说明                             |
| ---------- | ---------------------------------- |
| 主题     | `dark` / `light`                 |
| 热键     | Windows 全局热键                 |
| API 地址 | OpenAI 兼容接口的`base_url`      |
| API Key  | 模型服务密钥                     |
| 模型     | 服务商提供的模型标识             |
| 超时     | 单次请求超时秒数                 |
| 自启动   | 是否随当前 Windows 用户登录启动  |
| 开机自测 | 是否在开机启动时进入单词测验     |
| 自动难词 | 译文完成后是否自动分析并高亮难词 |

保存后程序会自动重启并应用配置。如果正在进行强制测验，重启会延迟到本轮完成。

以下字段只保留在 `config.json` 中，不在设置页面展示：

- `translation.target_language`
- `translation.system_prompt`

## 配置字段


| 字段                               | 默认值            | 说明                       |
| ------------------------------------ | ------------------- | ---------------------------- |
| `hotkey`                           | `ctrl+alt+t`      | 全局热键                   |
| `theme`                            | `dark`            | 深浅主题                   |
| `auto_start`                       | `true`            | 是否注册当前用户级开机启动 |
| `startup_review`                   | `true`            | 开机是否进行单词自测       |
| `api.base_url`                     | DeepSeek API 地址 | OpenAI 兼容接口地址        |
| `api.api_key`                      | 空                | API Key                    |
| `api.model`                        | `deepseek-chat`   | 模型名称                   |
| `api.timeout`                      | `10`              | 超时秒数                   |
| `translation.target_language`      | `auto`            | 自动中英互译或固定目标语言 |
| `translation.auto_difficult_words` | `true`            | 自动难词分析               |
| `translation.system_prompt`        | 内置翻译提示词    | 正文翻译系统提示词         |

## 项目结构

```text
Easy Translator
├── main.py
├── config.json
├── wordbook.json
├── requirements.txt
├── docs/
│   └── 设计文档.md
└── core/
    ├── capture.py
    ├── config.py
    ├── hotkey.py
    ├── lang.py
    ├── morphology.py
    ├── startup.py
    ├── theme.py
    ├── translator.py
    ├── tray.py
    ├── wordbook.py
    └── popup/
```

完整架构、线程模型和数据流见 [设计文档](docs/设计文档.md)

## 常见问题

### 按热键没有反应

- 检查是否有其他程序占用了相同热键。
- 在设置中修改热键并保存。
- 如果目标程序以管理员权限运行，普通权限的 Easy Translator 可能无法向它发送复制操作。

### 没有选中文字却弹出了输入框

这是预期行为。程序未捕获到选中文本时会进入手动输入模式。部分终端、远程桌面或受保护控件可能不响应模拟的 `Ctrl+C`。

### 翻译很慢

- 首段速度主要由所选模型、网络和服务商负载决定。
- Easy Translator 已使用流式输出，并将难词分析放在正文完成之后。
- 可以关闭“自动难词”，减少每次翻译后的第二次模型调用。
- 检查 API 地址、模型名称和超时设置是否适合当前服务商。

### 单词没有自动显示释义

关闭自动难词或模型未将该词判断为难词时，单词仍可悬停；在菜单中点击“翻译”即可按需查询。

### 设置保存后窗口消失

保存设置会自动重启程序。稍等片刻后检查系统托盘图标即可。
