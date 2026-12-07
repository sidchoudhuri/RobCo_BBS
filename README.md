# RobCo_BBS
*_A simple RobCo terminal hack game running on telnet_*
________________________
- launch it with `python robco.py`
- launch with `python robco-c64.py` for C64 ASCII compliant terminal
- launch with `python robco-c64+match.py` for C64 safe terminal hacking game with matching game as 2nd level

- launch with `OPENAI_API_KEY=... python robco-full-overlay.py` for the full version with AI chat, screen sizing (NAWS) and beeps; needs `symbols.json` beside it and `pip install telnetlib3 openai opencv-python-headless numpy`
  - camera modes: `--camera-bg`, `--overlay-test`, `--matrix-test`, `--camera-test`

- connect to the game with `telnet (your server ip) 6023`
