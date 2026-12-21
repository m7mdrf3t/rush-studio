# Making the models stronger for RUSH

Fine-tuning a 14B video model from scratch isn't realistic or needed. The gains come from LoRAs
(small add-on weights) plus a better pipeline around the model.

## 1. Brand style + camera LoRA (Wan 2.2 14B) - biggest win
- **Teaches:** black canvas, #FFF500 accents, upscale class-A places, warm practical light, and the motion you want: the character keeps moving while a fast handheld camera follows.
- **Data:** 20-60 clips of 2-5 s each that already look like RUSH: your best Higgsfield outputs you have rights to, your own phone footage of real upscale places, stock you've licensed. Mix wide, medium and close shots. No text overlays or logos burned in (they get learned).
- **Captions:** one plain English sentence per clip: who, action, place, camera move. `prepare_dataset.py` makes the sheet; you fill it.
- **Config:** `training/configs/rush_style_wan22.yaml`, trigger word `rushstyle`, ~2500 steps, spot A100 (~$3-5).
- **Check:** sample prompts every 250 steps; pick the checkpoint where the look is clear but faces and motion aren't distorted (usually 1500-2500).

## 2. Recurring characters - through the first frame
- Train a **character LoRA on Z-Image Turbo** (`rush_character_zimage.yaml`, trigger `rushchar1`) from 20-40 photos of one person or one designed character: varied angles, outfits, light and distance.
- Generate the first frame with the character LoRA, then animate it with **Wan 2.2 I2V** + the style LoRA. The video model keeps the face from the first frame, which is steadier and far cheaper than a video LoRA per character.
- Only use real people who agreed in writing to be RUSH characters.
- People stay secondary in most shots unless the shot needs them; the presets already frame them that way.

## 3. Pipeline upgrades (in order of value)
1. **Draft -> approve -> final at the same seed** (built). Drafts at 480p with the 4-step distill LoRAs cost ~1/10 of a final.
2. **Better first frames:** Qwen-Image-Edit 2511 to place the RUSH app screen on a phone, swap backgrounds, fix hands before animating.
3. **Video upscaling:** today an ffmpeg lanczos 2x baseline. Phase 2: a diffusion video upscaler (SeedVR2-class) as a second step for finals only; check its licence before adding.
4. **Frame interpolation:** today ffmpeg motion interpolation to 30/48/60 fps. Phase 2: RIFE, which handles fast camera moves with fewer artefacts.
5. **Longer clips:** chain clips by using the last frame of clip 1 as the first frame of clip 2 (the "use as input" button already does this for images; add "continue from last frame" for videos).
6. **Sound:** LTX-2.5 for clips with native ambience, or keep Egyptian Arabic voiceover from ElevenLabs and mux it in the finishing step.
7. **Wan-Animate-2** for "do exactly this move" shots driven by a phone reference video.

## 4. What I need from you to start training
- 20-60 RUSH-look clips (style LoRA) and 20-40 photos per character, in a folder.
- Written consent from anyone whose face or voice is used.
- 15 minutes to fill the captions sheet, or a yes to draft captions for you to correct.
