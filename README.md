# Your Personal AI Assistant you can call at any time!

The vision: To make it feel as if you hopped into a call with your own assistant

## How it works:
- you join a Discord voice channel (automatable via Short Cuts on iPhone for example)
- Discord bot joins automatically and greets you
- you say what you want to have: calendar entry, send mail or just a normal task that you would also ask any LLM
- bot transcribes whatever you say (silence check: if you don't say nothing for 2.5s it will start transcribing)
- bot sends transcribed message to your webhook in n8n
- n8n (powered by local Ollama) proceeds with text classifier decides what your task is (calendar, email, other task) and routes to fitting other n8n workflow
- workflow completes task
- workflow sends back voice message by edge-tts

## Requirements

- Debian 12+ or Ubuntu Server 24+
- Python 3.10+
- [Ollama](https://ollama.com) running locally
- [n8n](https://n8n.io) instance (self-hosted)
- A Discord bot token ([discord.com/developers](https://discord.com/developers))
- FFmpeg (`apt install ffmpeg`)

## Setup

**1. Clone & run setup**
```bash
git clone https://github.com/5h1n0biii/discord-ai-voice-assistant.git
cd discord-ai-voice-assistant
bash setup.sh
```

This installs all dependencies and creates a `.env` file from `.env.example`.

**2. Configure `.env`**
```bash
nano .env
```

| Variable | What to put there |
|---|---|
| `DISCORD_TOKEN` | Your bot token from the Discord Developer Portal |
| `DISCORD_USER_ID` | Your Discord user ID |
| `VOICE_CATEGORY_ID` | ID of the voice channel category |
| `N8N_WEBHOOK_URL` | Production webhook URL of your Discord Router workflow in n8n |
| `OLLAMA_URL` | URL of your Ollama instance (default: `http://localhost:11434`) |
| `LLM_MODEL` | The Ollama model to use, for example `qwen2.5:3b` or `llama3.1:8b`, I recommend at least 3b or 4b models |
| `WHISPER_MODEL` | Whisper model size: `tiny` / `base` / `small` / `medium` / `large` |
| `WHISPER_LANGUAGE` | Language code for transcription, for example `de` or `en` |
| `TTS_VOICE` | edge-tts voice name, e.g. `de-DE-KillianNeural` or `en-US-GuyNeural` |
| `CALLBACK_PORT` | Port the bot listens on for n8n callbacks (default: `8765`) |

**3. Set up n8n**

Import both workflow files into your n8n instance:

- `Discord_Router.json`: Your "controller node": receives messages from the bot, classifies and routes them
- `PersonalAssistant_for_Discord.json`: Your AI agent that is doing the work

In **Discord_Router.json**:
- Set your Ollama credentials
- Update the webhook URLs pointing to `discord-agent` to match your n8n domain

In **PersonalAssistant_for_Discord.json**:
- Set your Ollama credential
- Replace `[YOUR_NAME]`, `[YOUR_CITY]`, `[YOUR_LANGUAGE]`, `[YOUR_TIMEZONE]` in the system prompt
- Replace the example contacts with your real ones
- Replace `YOUR_LOCAL_IP` in the HTTP callback URL with the IP of the machine running the bot, for example 192.168.1.50
- If you want email/calendar: connect your Microsoft Outlook credentials and set your calendar ID
- Replace `YOUR_SESSION_KEY` with any string (used for conversation memory, for example `discord-bot`)
- Replace `[YOUR_BOT_NAME]` with whatever you want the bot to call itself, for example Jarvis

**4. Start the bot**
```bash
bash start.sh
```
## Customizing
- change `LLM_MODEL` in `.env` and the Ollama node in n8n for the model you want to choose
- change `TTS_VOICE` in `.env` to change the voice (Read [edge-tts docs](https://github.com/rany2/edge-tts) for this)
- change greeting when bot is joining your call in the code: `speak("hey")` in `bot.py` line 348

## Import Notice for Discord bot setup
1. Go to [discord.com/developers](https://discord.com/developers) and choose "New Application"
2. Under **Bot**: enable `SERVER MEMBERS INTENT` and `VOICE` permissions
3. Copy the token + paste into `.env` as `DISCORD_TOKEN`
4. Invite the bot to your server with at least these permissions: `Connect`, `Speak`, `Use Voice Activity`
