# Faraz Jam agents

Small programs that **read** the factory platform, analyse it, and **propose** actions. Each proposal appears in the app under **هوش تولید** (Insights), where a manager approves or dismisses it. Agents never change orders, never message anyone and never touch money.

| Agent | What it proposes |
|---|---|
| production | Cutting order for the next shift; which glass to combine to cut waste; which orders to rush |
| sales | Draft follow-up messages for customers who have gone quiet; draft delay notices (you send them yourself) |
| finance | Ready glass waiting to be delivered and paid for. Sepidar figures come later, **read-only** |
| marketing | Weekly content ideas from real production numbers. Camera highlights come later |

## Run (laptop now, the London RTX 5090 later)
1. In the app: Settings → "کلیدهای دسترسی عامل‌ها" → **+ کلید**. Copy the key.
2. Copy `agents.example.json` to `agents.json`. Set `platform_url` (the factory PC's address) and `token`.
3. `python run_agents.py --once`. Check the suggestions in the app. Then run `python run_agents.py` to keep it going.
4. **Optional local AI:** install [Ollama](https://ollama.com) and run `ollama pull qwen2.5:14b` (on the 5090, `qwen2.5:32b`). Without it, the agents use their rule-based output.

From London, the laptop/PC reaches the factory over the VPN. The platform is never exposed to the internet.
AI runs on your own GPU, not on a cloud API. US AI providers (including Claude and OpenAI) can't be used to run an Iran-based business's operations.

## Writing a new agent
Subclass `Agent` in `fjagent/agents.py`, implement `run(snap)`, call `self.post(...)` with a `key` (dedupe), and add it to `ALL`.
`snap` is `GET /api/agent/snapshot`: dashboard, open orders, forecast, cutting yield, customers, breakage, offcuts.
