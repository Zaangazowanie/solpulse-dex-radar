# RICKY — DEMO VIDEO BRIEF: SolPulse DEX Radar

**Deliverable:** one narrated MP4, 2:15–2:45 (target 2:30), 1920×1080, 30 fps, H.264 yuv420p, AAC 48 kHz, loudness ≈ −14 LUFS. Plus 6 keyframe JPEGs.

**What it is:** a live, open-source Solana DEX spread scanner. Judges score whether the numbers are real and whether the tool tells the truth. It does — including when the truth is "there is no edge". The video must show that honesty, not hide it.

---

## 1. Get the app running on Bob

The public repo is live:

```
https://github.com/Zaangazowanie/solpulse-dex-radar
```

On Bob:

```bash
git clone https://github.com/Zaangazowanie/solpulse-dex-radar.git
cd solpulse-dex-radar
python3 run.py
```

- Default port is 8787; if taken, use `PORT=8899 python3 run.py`.
- **No key is needed.** Without one it runs on public CoinGecko + GeckoTerminal. Everything works, only rate limits are tighter.
- If you want the Pro tier for a snappier demo, copy `/root/.config/solpulse/coingecko.env` from the VPS to `~/.config/solpulse/coingecko.env` on Bob (chmod 600). The app loads it automatically. **Never commit it, never show it on screen.**
- `python3 -m unittest discover tests` should print `OK` (23 tests). Run it on camera for 3 seconds if the video has room — it's the strongest proof.

Open `http://127.0.0.1:8787` (or your PORT) in a browser at **1920×1080**, browser zoom 100%, dark room, cursor visible.

---

## 2. Shot list (follow this order)

**Scene A — Hook (dashboard top, no scrolling)**
The masthead, the three status pills (CoinGecko tier, Solana RPC, slot), the stats row. Hold still; let the pills settle to green.

**Scene B — The spread book (scroll to the table)**
Scroll slowly down the table. Point at one row and walk left to right: Pair → Buy on → Sell on → Size → Gross → Fees → Impact → **Net**. Let the negative Net column land.

**Scene C — Ghost pools (stats row)**
Back up slightly so the "Ghost pools filtered" counter is in frame. This is the differentiator: pools that report a price while holding almost nothing.

**Scene D — Persistence (right edge of the table)**
Hover the Persistence column showing `persistent` / `fragile` / `one-block` / `gone`.

**Scene E — Wallet audit (scroll to the two-panel row)**
Paste a public Solana wallet with swap history, click **Audit**, wait for the result (10–20s). Let the weighted slippage number and the `suspect ref` badge show.

**Scene F — Safety (right panel)**
Paste `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v` (USDC), click **Verify**. The mint/freeze authority and slot appear.

**Scene G — Long-tail lab**
Click **Long-tail lab**, wait ~45s, scroll to the table. Six networks, every one reads "no net edge".

**Scene H — Close**
Footer with the CoinGecko attribution and the repo URL visible.

---

## 3. Narration script (≈2:30)

Speak the bracketed values **from the screen at record time** — substitute real numbers before generating TTS. Do not invent figures.

**[A] 0:00–0:18**
"Every DEX dashboard shows you a spread between two venues. Almost none of them show you what's left after you actually pay for it. SolPulse DEX Radar prices the whole trade — both venue fees, slippage on both legs — and then asks the only question that matters: would this still have been here when you clicked?"

**[B] 0:18–0:52**
"This is the live book on Solana: [N] venues, [N] pools, pulled from CoinGecko's onchain API. Every row is the same pair quoted on two different exchanges. Gross is the headline gap. Then fees. Then impact — the price moving against you as your own order goes through. Net is what's left. And you'll notice most of this column is red. That's not a bug. That's the actual market."

**[C] 0:52–1:08**
"A pool holding almost no tokens still reports a price, because price is just a reserve ratio. Those pools manufacture spectacular fake spreads. This counter — [N] pools filtered — is why the book doesn't lie to you. Every one is checked before it can reach the table."

**[D] 1:08–1:26**
"And a spread that vanishes in one block is worthless. Every scan is stored, so each row is labelled by how long it actually survived. Persistent means three or more consecutive snapshots. One-block means it existed once, then died."

**[E] 1:26–1:52**
"Now the other half: what a trader actually paid. Paste any public Solana wallet and the tool reconstructs each swap from the transaction's token balances, then compares it to the pool's own price at that exact minute. Hidden slippage, in basis points and in dollars. And when a trade appears to beat the market by more than five percent — which is impossible — the row is flagged as a bad reference instead of being reported as alpha."

**[F] 1:52–2:08**
"Every token is also verified onchain through Solana's mainnet RPC: mint authority, freeze authority, live supply, current slot. Data you can check yourself, not take on trust."

**[G] 2:08–2:28**
"The same engine runs across six networks — Base, Solana, HyperEVM, Monad, Arbitrum, Sonic. [N] venues on Base alone. And the verdict on every chain is the same: no net edge after fees. That's the finding. Long-tail arbitrage isn't waiting for you to find it; it's already gone."

**[H] 2:28–2:40**
"SolPulse DEX Radar. Open source, runs with no API key, and built to show you the spread you can't actually take. Link in the description."

*Total ≈ 2:40.*

---

## 4. Voice

Cartesia, same service the estate already uses.

**Catalogue** (pick a clear male or neutral English voice, then note its `cv_` id):
```
GET https://englishmetro.com/api/tts/catalogue
```

**Synthesis:**
```bash
curl -s -X POST https://englishmetro.com/api/tts/tts \
  -H "Content-Type: application/json" \
  -d '{"text":"<segment text>","voice":"cv_<id>","language":"en","speed":1.0}' \
  --output seg-01.mp3
```

Generate **one file per scene** (A–H) so you can re-time any segment without redoing the whole read. Concatenate with ffmpeg, not by hand.

Aim for 140–155 words per minute. If the read comes out long, tighten the script — do not speed the voice up past 1.05.

---

## 5. Picture and sound

Capture the screen at 1920×1080 / 30 fps. Keep the cursor visible but never park it on a number you're talking about.

```
ffmpeg -i raw-capture.mp4 -i narration.wav \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -r 30 \
  -c:a aac -ar 48000 -b:a 192k \
  -movflags +faststart demo-video.mp4
```

Loudness to −14 LUFS (two-pass):
```
ffmpeg -i demo-video.mp4 -af loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json -f null -
# then re-encode with the measured values
ffmpeg -i demo-video.mp4 -af loudnorm=I=-14:TP=-1.5:LRA=11:measured_I=<I>:measured_TP=<TP>:measured_LRA=<LRA>:measured_thresh=<thresh>:offset=<offset>:linear=true -c:v copy -c:a aac -ar 48000 demo-video-final.mp4
```

**Verify before you deliver — paste the output into your report:**
```
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height,r_frame_rate,pix_fmt,sample_rate,channels -of default=noprint_wrappers=1 demo-video-final.mp4
ffmpeg -i demo-video-final.mp4 -af ebur128=peak=true -f null - 2>&1 | tail -12
```

Hard gates:
- duration between 2:15 and 2:45
- 1920×1080, 30 fps, h264, yuv420p
- aac 48 kHz
- integrated loudness within −14 ± 2 LUFS

---

## 6. Keyframes (6 JPEGs)

Extract at the six most informative moments: hook, spread table, ghost-pool counter, wallet audit, safety panel, lab verdict.

```
ffmpeg -ss <t> -i demo-video-final.mp4 -frames:v 1 -vf scale=960:-1 -q:v 4 kf-0N.jpg
```

Each must be **≤ 80 KB** and 960 px wide. Check every one for clipped text and blank frames before handing over.

---

## 7. Where to put it

**MP4 lives on Bob only.** Never commit `.mp4` or `.wav` to any git repo.

```
<your render area>/10-long-tail-dex-radar/demo-video.mp4
<your render area>/10-long-tail-dex-radar/kf-01.jpg … kf-06.jpg
```

Post the absolute paths on **PR #2** in `Zaangazowanie/ag-bounty-studio`:

```
HACKATHON: VIDEO-READY 10-long-tail-dex-radar | mp4=<abs path> | dur=<mm:ss> | keyframes=<abs dir> | ffprobe=<pass>
```

AG collects the MP4 and commits the six keyframes to `bounties/10-long-tail-trading-markets/previews/`. Do not push them yourself unless AG asks.

---

## 8. Rules

- **Never fabricate a number on screen or in the voice-over.** If a figure isn't on the page, it doesn't go in the script.
- **Never show an API key**, the `.env` file, or a terminal with credentials in frame.
- **Do not commit** `.mp4`, `.wav`, or anything over 1 MB.
- **No `npm install`** — the app is pure Python + vanilla JS.
- **Do not touch** any other estate service on Bob or the VPS.
- If the app fails to start on Bob, stop and report the exact error on PR #2 rather than recording a broken demo.
