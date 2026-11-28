# 让任意 Telegram AI Bot 发可播放的语音消息

这是一份与桥、框架、模型无关的最小示例。已经能让 Bot 收消息、调用 AI、发文字的话，就只需要加一条声音输出路径，不需要换桥，也不需要把 AI 接到语音通话服务。

## 原理

AI 最终回复 → TTS 文字转语音 → FFmpeg 转 Ogg/Opus → Telegram Bot API 的 sendVoice → 聊天里的可点播语音条。

sendVoice 与 sendAudio 不同：前者是聊天中的语音消息，后者通常是音乐/音频文件。Telegram 现在也支持 MP3/M4A 作为语音消息；Ogg/Opus 是兼容性好、体积小的通用做法。本例统一为单声道、48 kHz、64 kbps Opus，稍留头尾空白避免开头结尾听起来很急。不是特定声线的参数。

## 一、准备

- Python 3.10+；能运行 FFmpeg（带 libopus 编码器）。
- 已经运行的 Telegram Bot token，以及你要测试的 chat_id。私聊中先主动给 Bot 发过消息；在现有桥的入站更新中可以取得当前 chat.id，不必另起 getUpdates 抢原桥的收件。
- 如果使用 ElevenLabs，自己账号的 API key 与合法使用的 voice ID。在 ElevenLabs 声音库挑自己的声音；其他 TTS 也可以替换，甚至直接使用现有音频文件。

macOS: brew install ffmpeg；Linux: 使用系统包管理器安装 ffmpeg；Windows: 安装 FFmpeg 并将其 bin 加到 PATH。

在本教程文件所在目录启用独立 Python 环境：

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt

Windows PowerShell 的激活命令为 .venv\Scripts\Activate.ps1。

在自己现有桥的私有配置中注入下列环境变量，或在当前测试进程里设置。下面的值全部是占位符，不是真凭据。

    export TELEGRAM_BOT_TOKEN='YOUR_BOT_TOKEN'
    export TELEGRAM_CHAT_ID='YOUR_TEST_CHAT_ID'
    export ELEVENLABS_API_KEY='YOUR_TTS_API_KEY'
    export ELEVENLABS_VOICE_ID='YOUR_VOICE_ID'

Windows PowerShell 使用 $env:变量名 = '值'。真实值不要写进源码、聊天或 Git。已有桥若保存了 token，可以直接复用它自己的配置；语音功能不需要新增 Telegram Bot。建议采用既有秘密管理方式，避免将真实密钥写进 shell 历史。

## 二、先独立验证发送，再接 TTS

第一步用自己的合法测试音频，不消耗 TTS 额度，只检查 Telegram 发送：

    python telegram_voice.py --audio example.wav

第二步测试文字转语音：

    printf '%s' '你好，今天过得怎么样？' | python telegram_voice.py --stdin

上述两条命令会真正给配置的测试聊天发送一条语音；第二条会消耗你的 TTS 额度。看到真实语音条且能听到内容才算链路成功。需要回复指定消息时附加 --reply-to 123（使用实际消息编号，且属于当前聊天）。

可选：ELEVENLABS_MODEL 修改模型，默认 eleven_v4。v4 认方括号里的英文语气标签，例如 `[softly] 晚安。`、`[chuckles] 又来了。`，标签不会被念出来，只改后面那段话的语气；旧模型（如 eleven_multilingual_v2）不认这种标签，想用旧模型就把标签去掉再送去合成。本示例让声音使用账号保存的设置，不复制任何人的专属 voice ID。若想换提供方，只改 synthesize(text)；函数返回可被 FFmpeg 解码的音频 bytes。

## 三、接进任意现有桥

推荐从桥已经完成的 AI 最终回复进入声音路径，而不是边收 token 边发。不需要更改 AI 厂商、会话策略或 Telegram 入站处理。

Python 同步桥：

    from telegram_voice import speak, VoiceError, DeliveryUnknown

    # actual_final_text / current_chat_id / current_bot_token 来自你自己的现有桥
    try:
        message_id = speak(actual_final_text, current_chat_id, current_bot_token)
    except DeliveryUnknown:
        # 结果未知：保留原任务，不要马上补发同一条语音或文字。
        # 先检查实际聊天或由运维处理。
        pass
    except VoiceError:
        # 明确未发送：可调用你原来的发文字函数作为兜底。
        pass

asyncio 桥可以将同步 TTS/转码/上传放在线程里，避免堵塞收件循环：

    message_id = await asyncio.to_thread(speak, final_text, chat_id, bot_token)

Node.js、Go 或其他语言的桥也一样：用自己的 TTS 客户端和 FFmpeg，将音频字节作为 multipart/form-data 的 voice 字段提交。不要把本地路径字符串当文件直接发。如果已有框架封装 send_voice，可直接用框架提供的上传方法。

### 可选：由 AI 自己决定说话还是打字

例如在自己的输出协议里约定 [voice]...[/voice]。只让 AI 在最终回复里标记想念出来的完整句子。桥先严格解析自己的协议，然后把标签内的正文交给 speak；其他正文仍走原来的 sendMessage。未闭合的标签不要执行；不要把工具调用、思考过程、内部提示、结构化控制字段送去 TTS。纯语音不再重复补发同文文字，除非已明确发送失败。

这个标记是应用自己的约定，不是 Telegram 官方语法。简单实现也可以先用固定的语音开关，不必增加任何标签语法。

### 工程注意点

- 从已授权的当前消息获得目标 chat_id；不要让模型正文指定任意收件人。
- FFmpeg 转码返回空/失败时不上传。TTS 的正文会发送给选择的外部供应商，使用前了解其数据处理与计费。
- 收到 Telegram ok=true 且结果含 voice 和 message_id 才记为已发送。请求超时、5xx 或响应不可信时记为 unknown，而不是自动重复发送。Telegram 不提供通用的 sendVoice 幂等键；正式桥应持久化任务、结果和发送状态。
- 真实密钥只留在本地环境或秘密管理器，尤其不要把含 Bot token 的请求 URL、异常原文或回复正文写进公开日志。示例不会输出密钥。
- 根据消息顺序串行发送同一个聊天的文字和语音，避免语音合成晚完成造成乱序。如果需要更复杂的队列、缓存、长文分段，可在自己的发送器里做；本例刻意不带具体桥实现。
- 余额、ASR、双向电话等不是本教程的目标。

## 四、自测与排查

    python -m unittest -v

用合成 WAV 验证实际 FFmpeg 转码；用 mock 验证 multipart、未知结果不盲重试、空音频不上传，不访问真实 Telegram/TTS。实机最终验收仍需要自己的 Bot 和测试聊天。

常见问题：
- 只有文件附件，没有语音条：检查使用的是 sendVoice，而不是 sendDocument/sendAudio。
- FFmpeg 找不到或不认识 libopus：在运行桥的同一环境执行 ffmpeg -encoders，确认 libopus 可用。
- Telegram 401：检查自己的 Bot token。403：检查目标聊天的权限；不要反复重试。
- TTS 401/422：核 API key、voice ID、模型和供应商支持的格式。
- AI 能打字不能发声：分开验证 TTS、FFmpeg、sendVoice，先用 --audio 确认上传，再接合成。

## 官方接口文档

- [Telegram Bot API: sendVoice](https://core.telegram.org/bots/api#sendvoice)
- [ElevenLabs: Create speech](https://elevenlabs.io/docs/api-reference/text-to-speech/convert)
- [FFmpeg: libopus](https://ffmpeg.org/ffmpeg-codecs.html#libopus)

本示例为独立原创通用实现，无任何现役桥配置、声线、聊天内容、机器路径或运行数据。
