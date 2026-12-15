# Marketing and new customers: plan

Goal: every day new content goes out, and every week new building projects (towers, residential blocks, villas) are found, contacted and followed up until they buy glass. It all runs on our own hardware (laptop now, London 5090 later) with local models.

## What runs by itself and what needs one tap

| Job | How | Automatic? |
|---|---|---|
| Find new projects | Agent collects public sources (below) + photos of site boards taken by our people → a **leads** list in the platform, scored by size and stage | Yes |
| Write the first message / email per project | Local LLM drafts in Persian using the project's details | Yes |
| Send email from the factory's own address | Our own mail server / domain (farazjam.com), max ~20 a day, one follow-up after 5 days, an opt-out line | Yes, after you approve the template once |
| Telegram / Bale / Rubika channel post | Their bot APIs, daily | Yes |
| Daily post content (photo/video + caption) | Camera highlights + finished-job photos → reel/caption drafted locally | Yes (made automatically) |
| Instagram post / WhatsApp Status | Office phone gets the ready post each morning: tap → share → done (≈1 minute) | One tap |
| Phone calls / site visits | Agent gives the salesperson a daily list with address, contact, talking points | Human |

### Why Instagram and WhatsApp stay "one tap"
- Instagram's posting API and the WhatsApp Business API are Meta business tools. Schedulers like Posty, Buffer and Later all post through them. Under US sanctions those tools aren't meant for Iran-based businesses, so automation through them can get the account closed.
- Unofficial "bot" posting tools are the most common way Instagram and WhatsApp accounts get banned. WhatsApp has no way to post a Status automatically at all.
- The Instagram page and the WhatsApp number are where customers already are. Losing them costs far more than one tap a day.

The same rule applies to Claude: Claude (a US service) doesn't run the factory's marketing or send its emails. The agents on our own machines do.

## Where new projects come from
- **Site boards**: every licensed building site in Iran has a board (تابلوی مشخصات پروژه) with the owner/builder, engineers and permit number. A driver or salesperson photographs boards around the city; the platform reads them (OCR on our GPU) and creates the lead. This is the best source.
- Public building-permit announcements from municipalities, and the engineering organisation (نظام مهندسی) where lists are public.
- New construction on maps (Neshan/Balad), and builder/developer pages and architecture offices on Instagram (read manually or exported, not scraped by a bot).
- Tenders for glass/facade work (مناقصه شیشه / نما) on public tender sites.
- Our own customers: dormant ones (the platform already flags them) and referrals.

## Daily content engine
1. The cameras record highlight clips (furnace opening, big panes coming out, loading trucks). See `CAMERAS.md`.
2. Each evening the marketing agent picks the best clips/photos and drafts: 1 reel idea + caption + hashtags, 1 story, 1 channel post.
3. In the morning they are in the platform's **ready to post** list. Telegram/Bale post automatically; Instagram/WhatsApp are one tap on the office phone.

## What is built already
- Marketing agent (weekly ideas) and sales agent (drafts for late or dormant customers) in `agents/`.
- Suggestions inbox (approve/dismiss).

## To build next
1. **Leads module** in the platform: projects, contacts, stage (foundation / structure / facade = buying time for glass), status (new → contacted → quote → won/lost), follow-up dates.
2. **Site-board photo → lead** (phone camera + local OCR).
3. **Outbox**: email sender from the factory's mail server, with daily limit, follow-ups and opt-out; Bale/Telegram channel poster.
4. **Ready-to-post** queue with share buttons for the office phone.
