# Cameras and ML (next phase)

Goal: use the existing CCTV to (1) record useful footage for marketing teasers, (2) measure and check glass sizes, (3) see what's happening at each station, (4) read plates at the gate. Everything runs on our own GPU (London 5090, or a GPU PC in the factory). Nothing is sent to a cloud service.

## What we need from the factory first
- NVR brand + model (photo of the label), number of channels, admin login.
- Confirm RTSP is enabled (Hikvision: `rtsp://user:pass@NVR_IP:554/Streaming/Channels/101`; Dahua: `rtsp://user:pass@NVR_IP:554/cam/realmonitor?channel=1&subtype=0`).
- Which camera sees which station (cutting table, furnace exit, washing, loading bay, gate).
- Upload bandwidth of the factory internet (decides whether we analyse in London or on a factory PC).

## Safety rules
- The NVR stays on the LAN. We only **read** streams. No port forwarding.
- A small "recorder" service reads RTSP sub-streams; full-quality clips are pulled only for chosen moments.

## Pipeline
```
NVR ─RTSP─► recorder (ffmpeg, factory LAN) ─► motion/event detector (YOLO, GPU)
                                         ├─► "highlight" clips → marketing folder → Marketing agent drafts a teaser plan
                                         ├─► size check at cutting table (fixed camera, calibrated with a ruler/ArUco markers)
                                         ├─► station activity → platform (pieces/hour, idle time)
                                         └─► gate camera → plate reader → relay (only family plates open)
```

## Status
- **Done:** live view in the app (`#/cameras`, manager+), NVR settings in Settings (admin), vision agent (`agents/vision/`) posting people/vehicles/busy per camera every minute, after-hours alerts, dataset collection for training.
- **Setup:** on the NVR create a user with Live View only. Settings → دوربین‌ها: brand, IP, port 80, that user, number of channels, names. On the GPU PC: `pip install ultralytics pillow` (+ CUDA PyTorch), copy `agents/vision/vision.example.json` to `vision.json`, set `platform_url` and a `suggest` key, run `python vision_agent.py --once`, then without `--once`.
- **Bandwidth:** sub-stream JPEGs (~30-80 KB) x 32 cameras every 10 s is about 1-2 Mbit/s; the factory upload measured ~8.8 Mbit/s.
- **Not reliable from CCTV:** counting individual glass sheets in a stack or measuring thickness. Stock comes from the platform; cameras check activity.

## Phases
1. **Live view in the app**: snapshots from the NVR (LAN only). Done.
2. **Highlights**: detect furnace door opening, glass coming off the furnace, loading trucks; keep 10–20 s clips in 4K; daily reel suggestions in the platform's suggestions inbox.
3. **Size measurement**: overhead camera above the cutting table, calibrated. Compare measured size with the piece's QR code; warn on mismatch > 2 mm. Accuracy depends on camera height and resolution, so test first.
4. **Gate ANPR**: separate dedicated ANPR camera + relay board; whitelist in the platform; a log of every open.

The platform side is ready: agents talk to it with an API key and post suggestions (`POST /api/suggestions`); a camera agent will use the same channel.
