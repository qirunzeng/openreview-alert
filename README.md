# OpenReview Alert

Get three audible pings when a paper receives an official decision. You can also watch new replies, follow several forums, or check all your submissions at a venue. Runs locally with the official [OpenReview API v2 client](https://github.com/openreview/openreview-py). The interactive prompts are in Chinese.

**[中文使用说明](#中文使用说明)** · [Download v1.0.0](https://github.com/qirunzeng/openreview-alert/archive/refs/tags/v1.0.0.zip)

## Quick start

Requires Python 3.9+ and an OpenReview account. Run the following in a terminal on macOS or Linux.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install https://github.com/qirunzeng/openreview-alert/archive/refs/tags/v1.0.0.zip
openreview-alert
```

Paste a paper URL or venue ID, choose a polling interval, and sign in when prompted. If you downloaded and unpacked the source archive, you can instead run `bash start.command` from its folder. This launcher sets up its own environment and uses `caffeinate` on macOS to prevent idle sleep.

## Examples

Replace the example IDs or submission number with your own. Quote URLs containing `&`.

```bash
# One paper, every two minutes
openreview-alert --forum 'https://openreview.net/forum?id=YOUR_ID' --interval 120

# A submission number is specific to its venue
openreview-alert --venue ICLR.cc/2027/Conference --number 42

# Multiple papers, even across venues
openreview-alert --forum FIRST_ID --forum SECOND_ID --event both

# Check your submissions at a venue once
openreview-alert --venue NeurIPS.cc/2026/Conference --all --once

# Play the three pings and preview a simulated result without signing in
openreview-alert --test-alert
```

| Option | Behavior |
| --- | --- |
| `--forum` | Paper URL or forum ID. Repeat to watch multiple papers. |
| `--venue` | Venue group URL or ID. Use with `--number` or `--all`. A venue alone implies `--all`. |
| `--event decision` | Default. Alert for existing and newly visible decisions. Exit once all watched papers have decisions, unless `--keep` is set. |
| `--event reply` | Treat existing replies as the baseline. Alert for new reply IDs, including reviews and comments. Edits to existing replies do not count. |
| `--event both` | Combine both modes and keep watching. A new decision triggers a single alert. |
| `--interval SECONDS` | Default 180, minimum 30. A failed poll waits a full interval before retrying. |
| `--once` | Poll once and exit. With reply mode this only shows the initial count. |
| `--status-file PATH` | Overwrite a dedicated local file with the latest timestamp and check status. |

### What counts as a decision?

The watcher checks the venue, submission, forum, decision invitation and field. It ignores deleted notes, pending values, ratings and meta-review recommendations. It supports API v2 venues using standard per-submission invitations and the venue's configured decision field. Legacy API v1 venues, custom workflows and results hidden from the logged-in account may be unavailable. A failed check is reported separately.

The first poll runs immediately. Alerts are grouped per poll and deduplicated in memory. Restarting resets the baseline and may alert again for visible decisions. On macOS, the watcher uses the system Ping sound and a desktop notification. Other platforms use the terminal bell, which may be disabled. Keep the terminal open and the computer awake and online. Press Ctrl+C to stop.

### Credentials and troubleshooting

Enter your email, password and any MFA response in the local terminal. The watcher does not save credentials. It also accepts `OPENREVIEW_USERNAME` and `OPENREVIEW_PASSWORD` from the environment. Never put passwords in a command, a config file or an issue. If login or access is denied, verify the account and paper URL in OpenReview, then retry with `--once`. Use longer intervals for many papers or if the service limits requests.

## 中文使用说明

下载并解压 [源码包](https://github.com/qirunzeng/openreview-alert/archive/refs/tags/v1.0.0.zip)，在项目目录打开终端，执行以下命令。

```bash
bash start.command
```

1. 粘贴论文链接或输入会议 ID。输入会议 ID 后可以指定投稿编号，直接回车会查询本人在该会议的投稿。
2. 输入间隔秒数，回车默认 180 秒，最短 30 秒。
3. 在本机输入 OpenReview 邮箱及密码，需要时完成 MFA。密码不显示，程序不会把密码或令牌写到文件里。
4. 首次立即检查。发现正式决定后连响三声，并显示结果和论文链接。Mac 还会尝试发送系统通知。请保持终端开启、电脑唤醒且联网，按 Ctrl+C 停止。

```bash
# 指定论文，每分钟检查一次
bash start.command --forum YOUR_ID --interval 60

# 同时关注正式结果和新回复
bash start.command --venue ICLR.cc/2027/Conference --number 42 --event both

# 不登录，试听三声并预览模拟结果
bash start.command --test-alert
```

默认只提醒正式决定，所有目标都出结果后退出。加 `--keep` 可继续监控决定变更。`--event reply` 只提醒启动后首次看到的回复，历史回复和普通编辑不会触发。检查失败单独提示。评审打分、Meta Review 建议和待定值不会触发正式决定提醒。适用于采用标准投稿与决定结构的 OpenReview API v2 会议，只能看到当前账号有权访问的内容。

如需记住目标，可在启动器同目录新建 `watch.local`，每行一个参数。仅在不带命令行参数运行 `bash start.command` 时读取，示例见 [watch.example](watch.example)。请勿在其中填写账号或密码。运行 `python3 -m unittest -v` 可离线测试，无需登录，测试不会响铃。
