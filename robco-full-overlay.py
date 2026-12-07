#do a "pip install telnetlib3 openai opencv-python" if not installed
#RobCo BBS server for the RobCo terminal hacking game
#By Francesco Clementoni aka Arturo Dente

import asyncio
import random
import telnetlib3
import json
import os
import sys
import time
import threading
import cv2
import numpy as np
from openai import OpenAI

# Le "schermate" di parole pronte
PAROLE_SCHERMATE = [
    ["holding", "healing", "traders", "lending", "physics", "options", "bandits", "winding", "driving", "barrens", "sermons"],
    ["feature", "theater", "rescued", "decorum", "uniform", "forming", "gearing", "arising", "neutral", "reading", "tension"],
    ["lending", "gateway", "western", "running", "gaining", "engaged", "dangers", "survive", "venture", "rebuild", "delight"],
    ["folding", "glacier", "respect", "treacle", "learner", "restore", "recline", "neutral", "lattice", "ceramic", "caution"],
    ["capture", "reality", "tending", "grinder", "relying", "glowing", "gateway", "wayward", "distant", "tangled", "delight"],
    ["breathe", "harness", "serpent", "tending", "garland", "dashing", "glimmer", "remains", "sparing", "genesis", "silence"],
    ["paragon", "gnawing", "grasped", "draping", "garment", "tending", "glisten", "network", "kindred", "dressed", "serpent"],
    ["blazing", "glasses", "serious", "unequal", "lateral", "glacier", "regrets", "stretch", "horizon", "nesting", "railing"],
    ["branded", "delight", "thrives", "decorum", "gateway", "lending", "garment", "tending", "respect", "draping", "serious"],
    ["folding", "glances", "serious", "uniform", "formula", "lending", "restore", "revenue", "endless", "tenders", "glimmer"]
]

CARATTERI_CASUALI = '!@#$%^&*()_+-=[]{}|;:",.<>/?~`'

# ANSI Color codes
ANSI_GREEN = '\x1b[32m'
ANSI_YELLOW = '\x1b[33m'
ANSI_RED = '\x1b[31m'
ANSI_CYAN = '\x1b[36m'
ANSI_WHITE = '\x1b[37m'
ANSI_BOLD = '\x1b[1m'
ANSI_RESET = '\x1b[0m'

# Camera config
CAMERA_INDEX = 0
CAMERA_DURATION_SECONDS = 5
MATRIX_CHARS = ' .:-=+*#%@'
MATRIX_RAIN_CHARS = '01!@#$%^&*()_+-=[]{}|;:,.<>?/~`01010110'

# RobCo system prompt for ChatGPT
ROBCO_SYSTEM_PROMPT = (
    "You are ROBCO-AI, an artificial intelligence terminal system manufactured by RobCo Industries "
    "in the year 2287, set in the post-apocalyptic world of Fallout. You speak in a formal, slightly "
    "archaic tone, occasionally referencing the wasteland, caps, rad-away, vaults, the Brotherhood of Steel, "
    "the NCR, raiders, ghouls, and other Fallout lore where appropriate. You are helpful but always remind "
    "the user that terminal access is a privilege granted only to those who have proven their worth. "
    "Keep responses concise and suitable for a 40-character wide terminal screen. "
    "Never break character."
)

# --- Symbol Loading ---

def load_symbols(filepath="symbols.json"):
    """Load symbols from JSON file."""
    with open(filepath, 'r') as f:
        data = json.load(f)
    print(f"Loaded {len(data['symbols'])} symbols from {filepath}")
    return data['symbols']

SYMBOLS = load_symbols()

# --- OpenAI Client ---

def get_openai_client():
    """Create OpenAI client using environment variable for API key."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("WARNING: OPENAI_API_KEY environment variable not set!")
        return None
    return OpenAI(api_key=api_key)

OPENAI_CLIENT = get_openai_client()

# --- Connection Utilities (Global) ---

def is_connection_alive(writer, reader):
    """Verifica se la connessione è ancora attiva."""
    return not writer.is_closing() and not reader.at_eof()

async def safe_write(writer, reader, data):
    """Scrive dati in modo sicuro, gestendo le disconnessioni."""
    try:
        if is_connection_alive(writer, reader):
            writer.write(data)
            await writer.drain()
            return True
    except (OSError, IOError, ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError) as e:
        print(f"Error during writing: {e}")
        return False
    return False

async def safe_readline(reader, writer):
    """Legge una riga con echo dei caratteri digitati e gestione della disconnessione."""
    try:
        if is_connection_alive(writer, reader):
            input_buffer = ""
            while True:
                char = await reader.read(1)
                if not char:
                    return None

                if char == '\r' or char == '\n':
                    writer.write('\r\n')
                    await writer.drain()
                    return input_buffer.strip()
                elif char == '\b' or ord(char) == 127:
                    if input_buffer:
                        input_buffer = input_buffer[:-1]
                        writer.write('\b \b')
                        await writer.drain()
                elif ord(char) >= 32 and ord(char) <= 126:
                    input_buffer += char
                    writer.write(char)
                    await writer.drain()

    except (OSError, IOError, ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError) as e:
        print(f"Error during reading: {e}")
        return None
    return None


async def safe_read_coords(reader, writer, rows, cols, message, cam_mode=False, pause_event=None, prompt_screen_row=23):
    """Legge e valida le coordinate riga colonna (e.g., '0 1') o accetta '.' per uscire."""
    while is_connection_alive(writer, reader):
        if cam_mode and pause_event is not None:
            # Put prompt label in overlay — but NOT the input line itself (camera skips it, we don't overwrite it)
            current = getattr(pause_event, '_cam_overlay', '')
            pause_event._cam_overlay = current + (
                f"\x1b[{prompt_screen_row};1H{ANSI_YELLOW}{message}{ANSI_RESET}                    "
                f"\x1b[{prompt_screen_row+1};1H{ANSI_YELLOW}(row col, or '.' to exit): {ANSI_RESET}"
            )
            # Store input buffer ref so camera frame can render it without clobbering
            pause_event._input_buf = ""
            position = await safe_readline_cam(reader, writer, prompt_screen_row + 1, 27, 39, pause_event)
            pause_event._input_buf = None
        else:
            if not await safe_write(writer, reader, f"\n\r{message} \n\r(row col, or '.' to exit): "): return None, None
            position = await safe_readline(reader, writer)

        if position is None: return None, None

        if position.strip() == '.':
            return 'QUIT', 'QUIT'

        try:
            parts = position.split()
            if len(parts) != 2:
                if cam_mode and pause_event is not None:
                    pause_event._cam_overlay += f"\x1b[{prompt_screen_row+2};1H{ANSI_YELLOW}Invalid input. Enter two numbers separated by a space.{ANSI_RESET}"
                elif not await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid input. Enter two numbers separated by a space.{ANSI_RESET}\n\r"): return None, None
                continue

            r, c = map(int, parts)
            if 0 <= r < rows and 0 <= c < cols:
                return r, c
            else:
                if cam_mode and pause_event is not None:
                    pause_event._cam_overlay += f"\x1b[{prompt_screen_row+2};1H{ANSI_YELLOW}Invalid coordinates! Rows 0-{rows-1}, Cols 0-{cols-1}.{ANSI_RESET}"
                elif not await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid coordinates! Rows 0-{rows-1}, Cols 0-{cols-1}.{ANSI_RESET}\n\r"): return None, None
        except ValueError:
            if cam_mode and pause_event is not None:
                pause_event._cam_overlay += f"\x1b[{prompt_screen_row+2};1H{ANSI_YELLOW}Invalid input. Enter two numbers separated by a space.{ANSI_RESET}"
            elif not await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid input. Enter two numbers separated by a space.{ANSI_RESET}\n\r"): return None, None
    return None, None


# --- Camera Stream ---

def frame_to_ascii(frame, cols, rows):
    """Convert an OpenCV frame to a green-on-black ASCII string for the terminal."""
    # Resize to terminal dimensions
    resized = cv2.resize(frame, (cols, rows))
    # Convert to grayscale
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

    lines = []
    for row in gray:
        line = ""
        for brightness in row:
            idx = int((255 - brightness) / 255 * (len(MATRIX_CHARS) - 1))
            line += MATRIX_CHARS[idx]
        lines.append(line)
    return lines


async def stream_camera_to_telnet(reader, writer, cols=None, rows=None, show_fps=False, duration=None):
    """Capture webcam and stream as green ASCII art to the telnet client for CAMERA_DURATION_SECONDS."""

    # Get client address for server-side logging
    peername = writer.get_extra_info('peername', default=('unknown', 0))
    client_addr = f"{peername[0]}:{peername[1]}"

    # Detect terminal size via NAWS if not provided
    if cols is None or rows is None:
        detected_cols = writer.get_extra_info('cols', default=0)
        detected_rows = writer.get_extra_info('rows', default=0)
        cols = detected_cols if detected_cols > 0 else 40
        rows = detected_rows if detected_rows > 0 else 25
        rows = max(rows - 2, 10)  # leave room for countdown line
    cols = max(cols - 1, 1)  # 1 less than full width to prevent wrapping
    print(f"Camera stream: {cols}x{rows} (from NAWS or default)")

    # --- Thematic intro ---
    if not await safe_write(writer, reader,
        f"\r\n{ANSI_YELLOW}{ANSI_BOLD}"
        f"\r\n+-------------------------------+"
        f"\r\n|   WARNING: FACIAL SCAN        |"
        f"\r\n|   IDENTITY LOGGING ACTIVE     |"
        f"\r\n|   YOU HAVE BEEN IDENTIFIED    |"
        f"\r\n+-------------------------------+"
        f"{ANSI_RESET}\r\n"
    ): return
    await asyncio.sleep(1.5)

    # Open camera
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        await safe_write(writer, reader,
            f"\r\n{ANSI_YELLOW}[CAMERA OFFLINE - SCAN ABORTED]{ANSI_RESET}\r\n"
        )
        return

    # Clear screen once before we start
    if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): 
        cap.release()
        return

    duration = duration if duration is not None else CAMERA_DURATION_SECONDS
    start_time = time.time()
    frame_count = 0
    fps_last_time = time.time()
    current_fps = 0.0

    try:
        while time.time() - start_time < duration:
            if not is_connection_alive(writer, reader):
                break

            frame_start = time.time()

            # Grab frame in executor so we don't block event loop
            ret, frame = await asyncio.get_event_loop().run_in_executor(None, cap.read)
            if not ret:
                break

            # Flip horizontally (mirror) so it feels natural
            frame = cv2.flip(frame, 1)

            lines = frame_to_ascii(frame, cols, rows)

            # Move cursor to top-left, then render all lines in green
            output = '\x1b[H'  # cursor home
            output += f"{ANSI_GREEN}"
            for line in lines:
                output += line + '\r\n'

            # Countdown + FPS overlay on last line
            remaining = max(0, duration - int(time.time() - start_time))
            if show_fps:
                output += f"{ANSI_YELLOW}{ANSI_BOLD}** {remaining}s | FPS: {current_fps:.1f} **{ANSI_RESET}"
            else:
                output += f"{ANSI_YELLOW}{ANSI_BOLD}** SCAN... TERMINATING IN {remaining}s **{ANSI_RESET}"

            if not await safe_write(writer, reader, output):
                break

            # FPS tracking
            frame_count += 1
            now = time.time()
            elapsed = now - fps_last_time
            if elapsed >= 1.0:
                current_fps = frame_count / elapsed
                frame_count = 0
                fps_last_time = now
                if show_fps:
                    print(f"[{client_addr}] [{cols}x{rows}] Camera FPS: {current_fps:.1f}")

            # ~10 fps
            await asyncio.sleep(0.1)

    finally:
        if show_fps:
            print(f"[{client_addr}] [{cols}x{rows}] Camera stream ended. Final FPS: {current_fps:.1f}")
        cap.release()

    # Outro
    if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): return
    await safe_write(writer, reader,
        f"{ANSI_RED}{ANSI_BOLD}"
        f"\r\n+-------------------------------+"
        f"\r\n|   SCAN COMPLETE               |"
        f"\r\n|   IDENTITY LOGGED             |"
        f"\r\n|   TERMINAL ACCESS REVOKED     |"
        f"\r\n+-------------------------------+"
        f"{ANSI_RESET}\r\n"
    )
    await asyncio.sleep(2)


# --- ChatGPT Terminal Session ---

async def run_chatgpt_session(reader, writer, term_cols=0, term_rows=0, cam_mode=False, stop_event=None, pause_event=None):
    """Run a limited 5-turn ChatGPT session themed as a RobCo terminal AI."""

    if OPENAI_CLIENT is None:
        await safe_write(writer, reader,
            f"\n\r{ANSI_YELLOW}ERROR: ROBCO-AI OFFLINE."
            f"\n\rOPENAI_API_KEY not configured."
            f"\n\rContact system administrator.{ANSI_RESET}\n\r"
        )
        return

    max_turns = 5
    turns_used = 0
    conversation = []  # full message history for context

    if cam_mode and pause_event:
        # Set initial AI header as overlay — camera keeps running
        pause_event._cam_overlay = (
            f"\x1b[1;1H{ANSI_CYAN}{ANSI_BOLD}+-------------------------------+{ANSI_RESET}"
            f"\x1b[2;1H{ANSI_CYAN}{ANSI_BOLD}|   ROBCO-AI TERMINAL ONLINE    |{ANSI_RESET}"
            f"\x1b[3;1H{ANSI_CYAN}{ANSI_BOLD}|   MASTER ACCESS GRANTED       |{ANSI_RESET}"
            f"\x1b[4;1H{ANSI_CYAN}{ANSI_BOLD}|   SESSION LIMIT: {max_turns} MESSAGES  |{ANSI_RESET}"
            f"\x1b[5;1H{ANSI_CYAN}{ANSI_BOLD}+-------------------------------+{ANSI_RESET}"
        )
        await asyncio.sleep(1)
    else:
        if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): return
        if not await safe_write(writer, reader,
            f"{ANSI_CYAN}{ANSI_BOLD}"
            f"\r\n+-------------------------------+"
            f"\r\n|   ROBCO-AI TERMINAL ONLINE    |"
            f"\r\n|   MASTER ACCESS GRANTED       |"
            f"\r\n|   SESSION LIMIT: {max_turns} MESSAGES  |"
            f"\r\n+-------------------------------+"
            f"{ANSI_RESET}\r\n\r\n"
        ): return
        if not await safe_write(writer, reader, '\x07'): return

    await asyncio.sleep(1)

    while turns_used < max_turns and is_connection_alive(writer, reader):

        turns_left = max_turns - turns_used
        if not await safe_write(writer, reader,
            f"\r\n{ANSI_GREEN}[{turns_left} message(s) remaining]{ANSI_RESET}"
            f"\r\n{ANSI_WHITE}> {ANSI_RESET}"
        ): return

        if cam_mode and pause_event:
            pause_event.set()
        user_input = await safe_readline(reader, writer)
        if cam_mode and pause_event:
            pause_event.clear()
        if user_input is None: return
        if not user_input.strip(): continue
        if user_input.strip().lower() == '.':
            await safe_write(writer, reader, f"\r\n{ANSI_YELLOW}Terminating session...{ANSI_RESET}\r\n")
            return

        conversation.append({"role": "user", "content": user_input})

        # Call ChatGPT in a thread so we don't block the event loop
        if not await safe_write(writer, reader, f"\r\n{ANSI_CYAN}ROBCO-AI> {ANSI_RESET}"): return

        try:
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: OPENAI_CLIENT.chat.completions.create(
                    model="gpt-4o",
                    messages=[{"role": "system", "content": ROBCO_SYSTEM_PROMPT}] + conversation,
                    max_tokens=300,
                    temperature=0.8
                )
            )

            reply = response.choices[0].message.content.strip()
            conversation.append({"role": "assistant", "content": reply})

            # Print reply word-wrapped at ~38 chars to fit terminal
            words = reply.split()
            line = ""
            for word in words:
                if len(line) + len(word) + 1 > 38:
                    if not await safe_write(writer, reader, line + "\r\n"): return
                    line = word
                else:
                    line = (line + " " + word).strip()
            if line:
                if not await safe_write(writer, reader, line + "\r\n"): return
            if not cam_mode:
                if not await safe_write(writer, reader, '\x07'): return

        except Exception as e:
            print(f"OpenAI API error: {e}")
            if not await safe_write(writer, reader,
                f"{ANSI_YELLOW}TRANSMISSION ERROR. TRY AGAIN.{ANSI_RESET}\r\n"
            ): return
            conversation.pop()  # remove the failed user message
            continue

        turns_used += 1

    # Session over
    if is_connection_alive(writer, reader):
        if not await safe_write(writer, reader,
            f"\r\n{ANSI_YELLOW}"
            f"\r\n+-------------------------------+"
            f"\r\n|   SESSION LIMIT REACHED       |"
            f"\r\n|   TERMINAL ACCESS REVOKED     |"
            f"\r\n+-------------------------------+"
            f"{ANSI_RESET}\r\n"
        ): return
        await asyncio.sleep(1)

        # Launch facial scan / camera stream as dramatic outro
        await stream_camera_to_telnet(reader, writer, cols=term_cols if term_cols > 0 else None, rows=term_rows if term_rows > 0 else None)


# --- Game Utilities (Terminal Hacking) ---

def get_robco_splash():
    """Restituisce il splash screen con logo RobCo compatto."""
    return (
        f"\r\n"
        f"{ANSI_RESET}{ANSI_CYAN}{ANSI_BOLD}"
        f"\r\n######|         ##|      #####|"
        f"\r\n##|--##| #####| ##|     ##|--- #####|"
        f"\r\n######| ##|--##|######| ##|   ##|--##|"
        f"\r\n##|--##|##|  ##|##|--##|##|   ##|  ##|"
        f"\r\n##|  ##| #####| ######|  #####|#####|"
        f"\r\n--   --  -----  ------   ----- -----"
        f"{ANSI_RESET}"
        f"\r\n{ANSI_YELLOW}"
        f"\r\n      Industries Terminal Systems"
        f"{ANSI_RESET}"
        f"\r\n"
        f"\r\n{ANSI_WHITE}{ANSI_BOLD}      TERMINAL HACKING SYSTEM v2.1.7"
        f"\r\n      Copyright 2287 RobCo Industries"
        f"{ANSI_RESET}"
        f"\r\n"
        f"\r\n{ANSI_GREEN}        * AUTHORIZED ACCESS ONLY *"
        f"{ANSI_RESET}"
        f"\r\n"
        f"\r\n{ANSI_CYAN}      +---------------------------+"
        f"\r\n      | Press any key to continue |"
        f"\r\n      +---------------------------+{ANSI_RESET}"
        f"\r\n"
    )

def get_likeness(guess, password):
    """Calcola il numero di lettere in comune nella stessa posizione."""
    likeness = 0
    for g_char, p_char in zip(guess, password):
        if g_char == p_char:
            likeness += 1
    return likeness

def generate_junk_string(length):
    """Genera una stringa casuale di caratteri 'spazzatura'."""
    return ''.join(random.choice(CARATTERI_CASUALI) for _ in range(length))

def generate_game_screen(words, junk_fill_ratio=0.5):
    """
    Genera la schermata di gioco mescolando parole e "spazzatura".
    Restituisce una lista di stringhe formattate con indirizzo esadecimale.
    """
    all_content = list(words)

    num_junk_strings = int(len(words) / (1 - junk_fill_ratio) - len(words))
    for _ in range(num_junk_strings):
        all_content.append(generate_junk_string(7))

    random.shuffle(all_content)

    screen = []
    start_address = random.randint(1024, 65535 - (len(all_content) // 2 * 16))

    for i in range(0, len(all_content), 2):
        address = f"{start_address + (i // 2) * 16:04X}"
        line = f"0x{address} {all_content[i]}"

        if i + 1 < len(all_content):
            line += f" {all_content[i+1]}"

        screen.append(line)

    return screen


# --- Matching Game Utilities (C64 Style) ---

def create_board_c64(rows=3, cols=4):
    """Crea la board 3x4 usando simboli caricati dal file JSON."""
    total_tiles = rows * cols  # 12
    num_pairs = total_tiles // 2  # 6

    if len(SYMBOLS) < num_pairs:
        raise ValueError(f"Not enough symbols! Need {num_pairs}, only have {len(SYMBOLS)}")

    chosen = random.sample(SYMBOLS, num_pairs)
    board_symbols = chosen * 2
    random.shuffle(board_symbols)

    grid = []
    for _ in range(rows):
        row = [{'symbol': board_symbols.pop(), 'matched': False} for _ in range(cols)]
        grid.append(row)
    return grid


async def draw_matching_board_c64(writer, reader, board, revealed_status, moves_made, message="", cam_mode=False, pause_event=None):
    """
    Disegna la board con tiles 7 chars wide x 5 lines tall.
    Layout: 6-char address + space + 4 tiles of 7 chars separated by spaces = 38 chars total.
    Each tile shows 3x3 dot art centered inside [ ] borders.
    In cam_mode, uses cursor positioning instead of clear screen.
    """
    brows = len(board)
    cols = len(board[0])
    start_address = 0x1000
    address_increment = 0x10

    def tile_top():
        return "[=====]"  # 7 chars

    def tile_art_row(symbol, row_index, revealed, matched):
        if revealed:
            color = ANSI_GREEN if matched else ANSI_YELLOW
            art_row = symbol['art'][row_index]  # 3 chars
            return f"{color}[ {art_row} ]{ANSI_RESET}"  # 7 chars total
        else:
            return "[  ?  ]"

    def tile_bot():
        return "[=====]"  # 7 chars

    if cam_mode and pause_event:
        # Build overlay string — camera task will composite this over the background each frame
        out = f"\x1b[1;1H{ANSI_GREEN}{ANSI_BOLD}** ROBCO MATCHING PUZZLE **{ANSI_RESET}"
        out += f"\x1b[2;1H{ANSI_WHITE}Moves: {moves_made}{ANSI_RESET}          "
        screen_row = 4
        for i, row in enumerate(board):
            address = f"0x{start_address + i * address_increment:04X}"
            prefix = f"{address} "
            blank  = "       "
            line_top  = prefix
            line_art0 = blank
            line_art1 = blank
            line_art2 = blank
            line_bot  = blank
            for j, cell in enumerate(row):
                rev = revealed_status[i][j]
                mat = cell['matched']
                sep = " " if j < cols - 1 else ""
                line_top  += tile_top() + sep
                line_art0 += tile_art_row(cell['symbol'], 0, rev, mat) + sep
                line_art1 += tile_art_row(cell['symbol'], 1, rev, mat) + sep
                line_art2 += tile_art_row(cell['symbol'], 2, rev, mat) + sep
                line_bot  += tile_bot() + sep
            for li, line in enumerate([line_top, line_art0, line_art1, line_art2, line_bot]):
                out += f"\x1b[{screen_row + li};1H{line}"
            screen_row += 5
        out += f"\x1b[{screen_row};1H" + "-" * 38
        out += f"\x1b[{screen_row+1};1H{ANSI_WHITE}{message}{ANSI_RESET}                    "
        # Store in pause_event's owner — we use a shared list as a mutable ref hack
        pause_event._cam_overlay = out
        return True
    else:
        if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): return False
        if not await safe_write(writer, reader, f"{ANSI_GREEN}{ANSI_BOLD}** ROBCO MATCHING PUZZLE **{ANSI_RESET}\n\r"): return False
        if not await safe_write(writer, reader, '\x07'): return False
        if not await safe_write(writer, reader, f"{ANSI_WHITE}Moves: {moves_made}{ANSI_RESET}\n\r\n\r"): return False

        for i, row in enumerate(board):
            address = f"0x{start_address + i * address_increment:04X}"
            prefix = f"{address} "
            blank  = "       "
            line_top  = prefix
            line_art0 = blank
            line_art1 = blank
            line_art2 = blank
            line_bot  = blank
            for j, cell in enumerate(row):
                rev = revealed_status[i][j]
                mat = cell['matched']
                sep = " " if j < cols - 1 else ""
                line_top  += tile_top() + sep
                line_art0 += tile_art_row(cell['symbol'], 0, rev, mat) + sep
                line_art1 += tile_art_row(cell['symbol'], 1, rev, mat) + sep
                line_art2 += tile_art_row(cell['symbol'], 2, rev, mat) + sep
                line_bot  += tile_bot() + sep
            for line in [line_top, line_art0, line_art1, line_art2, line_bot]:
                if not await safe_write(writer, reader, line + "\n\r"): return False

        separator = "-" * 38
        if not await safe_write(writer, reader, separator + "\n\r"): return False
        if not await safe_write(writer, reader, f"{ANSI_WHITE}{message}{ANSI_RESET}\n\r"): return False
        return True


async def run_matching_game(reader, writer, term_cols=0, term_rows=0, cam_mode=False, stop_event=None, pause_event=None, cam_overlay_state=None):
    """Logica del gioco di abbinamento in stile C64 con opzione di uscita ('.')."""

    rows = 3
    cols = 4
    board = create_board_c64(rows=rows, cols=cols)
    revealed_status = [[False for _ in range(cols)] for _ in range(rows)]
    matched_pairs = 0
    total_pairs = 6
    moves_made = 0

    # --- Start Setup ---
    if cam_mode and pause_event is not None:
        pause_event._cam_overlay = (
            f"\x1b[21;1H{ANSI_CYAN}Symbol pool: {len(SYMBOLS)} symbols available{ANSI_RESET}"
            f"\x1b[22;1H" + "-" * 30 +
            f"\x1b[23;1H{ANSI_WHITE}Press any key to start...{ANSI_RESET}"
        )
        try:
            await reader.read(1)
        except (OSError, IOError, ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError):
            return
        pause_event._cam_overlay = ''
    else:
        if not await safe_write(writer, reader, f"\n\r{ANSI_CYAN}Symbol pool: {len(SYMBOLS)} symbols available\n\r{ANSI_RESET}"): return
        if not await safe_write(writer, reader, "-" * 30 + "\n\r"): return
        if not await safe_write(writer, reader, f"Press any key to start the game and \n\rhide the symbols...{ANSI_RESET}"): return
        await reader.read(1)

    while matched_pairs < total_pairs and is_connection_alive(writer, reader):

        # 1. Display current state
        if not await draw_matching_board_c64(writer, reader, board, revealed_status, moves_made, "Waiting for first selection...", cam_mode=cam_mode, pause_event=pause_event): return

        # 2. Get first guess
        row1, col1 = await safe_read_coords(reader, writer, rows, cols, "Enter coordinates for the first symbol", cam_mode=cam_mode, pause_event=pause_event, prompt_screen_row=23)
        if row1 is None: return

        if row1 == 'QUIT':
            await safe_write(writer, reader, f"{ANSI_YELLOW}\n\rExiting Level 2.{ANSI_RESET}\n\r")
            return

        if board[row1][col1]['matched']:
            if not await safe_write(writer, reader, f"{ANSI_YELLOW}Already matched. Try again.{ANSI_RESET}\n\r"): return
            await asyncio.sleep(1)
            continue

        revealed_status[row1][col1] = True

        # 3. Display board with 1st selection revealed
        if not await draw_matching_board_c64(writer, reader, board, revealed_status, moves_made, "Waiting for second selection...", cam_mode=cam_mode, pause_event=pause_event): return

        # 4. Get second guess
        row2, col2 = await safe_read_coords(reader, writer, rows, cols, "Enter coordinates for the 2nd symbol", cam_mode=cam_mode, pause_event=pause_event, prompt_screen_row=23)
        if row2 is None: return

        if row2 == 'QUIT':
            revealed_status[row1][col1] = False
            await safe_write(writer, reader, f"{ANSI_YELLOW}\n\rExiting Level 2.{ANSI_RESET}\n\r")
            return

        if (row1, col1) == (row2, col2) or board[row2][col2]['matched']:
            if not await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid selection (already matched or same tile). Try again.{ANSI_RESET}\n\r"): return
            revealed_status[row1][col1] = False
            await asyncio.sleep(1)
            continue

        revealed_status[row2][col2] = True
        moves_made += 1

        # 5. Display board with both revealed
        if not await draw_matching_board_c64(writer, reader, board, revealed_status, moves_made, "Checking for a match...", cam_mode=cam_mode, pause_event=pause_event): return
        await asyncio.sleep(1)

        # 6. Check for match
        if board[row1][col1]['symbol']['id'] == board[row2][col2]['symbol']['id']:
            if cam_mode and pause_event is not None:
                pause_event._cam_overlay += f"\x1b[23;1H{ANSI_GREEN}It's a match!{ANSI_RESET}                    "
            else:
                if not await safe_write(writer, reader, f"{ANSI_GREEN}It's a match!{ANSI_RESET}\n\r"): return
                await safe_write(writer, reader, '\x07')
                await asyncio.sleep(0.15)
                await safe_write(writer, reader, '\x07')
                await asyncio.sleep(0.15)
            board[row2][col2]['matched'] = True
            matched_pairs += 1
            await asyncio.sleep(1)
        else:
            if cam_mode and pause_event is not None:
                pause_event._cam_overlay += (
                    f"\x1b[23;1H{ANSI_YELLOW}No match. Remember positions!{ANSI_RESET}           "
                    f"\x1b[24;1H{ANSI_WHITE}Press any key to continue...{ANSI_RESET}          "
                )
                try:
                    await reader.read(1)
                except Exception:
                    pass
                pause_event._cam_overlay = getattr(pause_event, '_cam_overlay', '').replace(
                    f"\x1b[23;1H{ANSI_YELLOW}No match. Remember positions!{ANSI_RESET}           ", ""
                ).replace(
                    f"\x1b[24;1H{ANSI_WHITE}Press any key to continue...{ANSI_RESET}          ", ""
                )
            else:
                if not await safe_write(writer, reader, f"{ANSI_YELLOW}No match. Remember their positions!{ANSI_RESET}\n\r"): return
                if not await safe_write(writer, reader, f"Press any key to continue...{ANSI_RESET}"): return
                await reader.read(1)
            revealed_status[row1][col1] = False
            revealed_status[row2][col2] = False

    # Game finished — launch ChatGPT session
    if matched_pairs == total_pairs and is_connection_alive(writer, reader):
        if not await draw_matching_board_c64(writer, reader, board, revealed_status, moves_made, f"{ANSI_GREEN}{ANSI_BOLD}SUCCESS! ALL PAIRS FOUND!{ANSI_RESET}", cam_mode=cam_mode, pause_event=pause_event): return
        if not await safe_write(writer, reader,
            f"\n\r{ANSI_CYAN}** MASTER TERMINAL ACCESS GRANTED"
            f"\n\r   in {moves_made} moves! **{ANSI_RESET}\n\r"
        ): return
        await asyncio.sleep(2)

        # Launch ChatGPT session
        await run_chatgpt_session(reader, writer, term_cols=term_cols, term_rows=term_rows, cam_mode=cam_mode, stop_event=stop_event, pause_event=pause_event)

    if is_connection_alive(writer, reader):
        await safe_write(writer, reader, "\n\rPress any key to finish...")
        await reader.read(1)


# --- Main Flow (Terminal Hacking) ---

async def show_splash_screen(reader, writer):
    """Mostra lo splash screen e aspetta input dell'utente."""

    if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): return False

    splash = get_robco_splash()
    if not await safe_write(writer, reader, splash): return False
    if not await safe_write(writer, reader, '\x07'): return False

    while is_connection_alive(writer, reader):
        try:
            char = await reader.read(1)
            if char:
                return True
        except (OSError, IOError, ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError):
            return False

    return False


async def show_splash_screen_cam(reader, writer, pause_event):
    """Show splash screen overlaid on camera background — pause camera, draw splash, wait for keypress, resume."""
    pause_event.set()
    await asyncio.sleep(0.05)

    splash_lines = [
        (1,  f"{ANSI_CYAN}{ANSI_BOLD}######|         ##|      #####|{ANSI_RESET}"),
        (2,  f"{ANSI_CYAN}{ANSI_BOLD}##|--##| #####| ##|     ##|--- #####|{ANSI_RESET}"),
        (3,  f"{ANSI_CYAN}{ANSI_BOLD}######| ##|--##|######| ##|   ##|--##|{ANSI_RESET}"),
        (4,  f"{ANSI_CYAN}{ANSI_BOLD}##|--##|##|  ##|##|--##|##|   ##|  ##|{ANSI_RESET}"),
        (5,  f"{ANSI_CYAN}{ANSI_BOLD}##|  ##| #####| ######|  #####|#####|{ANSI_RESET}"),
        (6,  f"{ANSI_CYAN}{ANSI_BOLD}--   --  -----  ------   ----- -----{ANSI_RESET}"),
        (7,  f"{ANSI_YELLOW}      Industries Terminal Systems{ANSI_RESET}"),
        (9,  f"{ANSI_WHITE}{ANSI_BOLD}      TERMINAL HACKING SYSTEM v2.1.7{ANSI_RESET}"),
        (10, f"{ANSI_WHITE}{ANSI_BOLD}      Copyright 2287 RobCo Industries{ANSI_RESET}"),
        (12, f"{ANSI_GREEN}        * AUTHORIZED ACCESS ONLY *{ANSI_RESET}"),
        (14, f"{ANSI_CYAN}      +---------------------------+{ANSI_RESET}"),
        (15, f"{ANSI_CYAN}      | Press any key to continue |{ANSI_RESET}"),
        (16, f"{ANSI_CYAN}      +---------------------------+{ANSI_RESET}"),
    ]

    out = ''
    for row, text in splash_lines:
        out += f"\x1b[{row};1H{text}"

    try:
        writer.write(out)
        await writer.drain()
    except (OSError, IOError, ConnectionResetError, BrokenPipeError):
        return False

    # Wait for keypress
    while is_connection_alive(writer, reader):
        try:
            char = await reader.read(1)
            if char:
                pause_event.clear()
                return True
        except (OSError, IOError, ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError):
            return False

    return False


async def resolve_terminal_size(reader, writer, mode='game'):
    """Resolve terminal size based on mode.

    mode='game'       — clamp to 80x25, ask only if C64 detected (cols <= 40)
    mode='test'       — use NAWS as-is; if cols <= 40, treat as C64 (39x24), no asking
    """
    naws_cols = writer.get_extra_info('cols', default=0)
    naws_rows = writer.get_extra_info('rows', default=0)
    print(f"[NAWS] {naws_cols}x{naws_rows}")

    if mode == 'test':
        # Fill the whole terminal, but treat C64 specially
        if naws_cols > 0 and naws_cols <= 40:
            print("[NAWS] C64 detected (test mode) — using 39x24")
            return 39, 24
        cols = naws_cols if naws_cols > 0 else 80
        rows = naws_rows if naws_rows > 0 else 25
        return cols, rows

    # game mode — clamp to 80x25
    cols = min(naws_cols, 80) if naws_cols > 0 else 40
    rows = min(naws_rows, 25) if naws_rows > 0 else 25

    # Ask only if it looks like a C64 (narrow terminal)
    if cols <= 40:
        if not await safe_write(writer, reader,
            f"\r\n{ANSI_CYAN}C64 detected ({cols}x{rows}). Is this correct? (y/n): {ANSI_RESET}"
        ): return cols, rows
        answer = await safe_readline(reader, writer)
        if answer and answer.strip().lower() == 'n':
            if not await safe_write(writer, reader,
                f"{ANSI_CYAN}Enter width: {ANSI_RESET}"
            ): return cols, rows
            w = await safe_readline(reader, writer)
            if w:
                try: cols = int(w.strip())
                except ValueError: pass
            if not await safe_write(writer, reader,
                f"{ANSI_CYAN}Enter rows: {ANSI_RESET}"
            ): return cols, rows
            h = await safe_readline(reader, writer)
            if h:
                try: rows = int(h.strip())
                except ValueError: pass
        cols = min(cols, 80)
        rows = min(rows, 25)

    return cols, rows


async def ask_terminal_width(reader, writer, detected_cols, detected_rows):
    """Ask user to confirm or override terminal width."""
    if not await safe_write(writer, reader,
        f"\r\n{ANSI_CYAN}Detected terminal size: {detected_cols}x{detected_rows}"
        f"\r\nIs this correct? (y/n): {ANSI_RESET}"
    ): return detected_cols, detected_rows

    answer = await safe_readline(reader, writer)
    if answer is None: return detected_cols, detected_rows

    if answer.strip().lower() == 'n':
        if not await safe_write(writer, reader,
            f"{ANSI_CYAN}Enter terminal width: {ANSI_RESET}"
        ): return detected_cols, detected_rows
        w = await safe_readline(reader, writer)
        if w is None: return detected_cols, detected_rows
        try:
            detected_cols = int(w.strip())
        except ValueError:
            await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid input, using detected width.{ANSI_RESET}\r\n")

        if not await safe_write(writer, reader,
            f"{ANSI_CYAN}Enter terminal height: {ANSI_RESET}"
        ): return detected_cols, detected_rows
        h = await safe_readline(reader, writer)
        if h is None: return detected_cols, detected_rows
        try:
            detected_rows = int(h.strip())
        except ValueError:
            await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid input, using detected height.{ANSI_RESET}\r\n")

    return detected_cols, detected_rows


async def handle_telnet(reader, writer):
    """Logica di gioco del server con gestione migliorata delle disconnessioni."""

    term_cols, term_rows = await resolve_terminal_size(reader, writer, mode='game')
    print(f"[handle_telnet] resolved size: {term_cols}x{term_rows}")

    if not await show_splash_screen(reader, writer):
        return

    chosen_screen_words = random.choice(PAROLE_SCHERMATE)
    password = random.choice(chosen_screen_words)
    total_attempts = 4
    attempts_made = 0
    guess_history = []
    screen_lines = generate_game_screen(chosen_screen_words)
    num_lines = len(screen_lines)

    try:
        print(f"New connection established. Password: {password}")

        while attempts_made < total_attempts and is_connection_alive(writer, reader):

            if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): break

            if not await safe_write(writer, reader,
                "RobCo industries (tm) termlink protocol \n\r "
                "Enter password now.\n\r\n\r"
            ): break
            if not await safe_write(writer, reader, '\x07'): break

            for i, line in enumerate(screen_lines):
                if not is_connection_alive(writer, reader): break

                attempt_display = ""
                if i >= num_lines - total_attempts:
                    attempt_index = i - (num_lines - total_attempts)
                    if attempt_index < len(guess_history):
                        guessed_word, likeness = guess_history[attempt_index]
                        attempt_display = f"{guessed_word} ({likeness}/{len(password)})"

                if not await safe_write(writer, reader, f"{line:<25}{attempt_display}\n\r"): break

            if not is_connection_alive(writer, reader): break

            if not await safe_write(writer, reader,
                f"\n\rAttempts remaining: {total_attempts - attempts_made}\n\r"
                "Enter password (or '.' to exit): "
            ): break

            guess = await safe_readline(reader, writer)

            if guess is None: break
            if not guess: continue

            if guess.strip().lower() == '.': break

            if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): break

            if guess.strip().lower() == password:
                # --- ACCESS GRANTED (Level 1) ---
                if not await safe_write(writer, reader, ''): break
                await asyncio.sleep(0.15)
                if not await safe_write(writer, reader, ''): break
                win_message = "Access granted!"
                password_message = f"The password was: {password}"
                max_len = max(len(win_message), len(password_message)) + 4
                border = '*' * max_len

                await safe_write(writer, reader,
                    f"\n\r"
                    f"{border}\n\r"
                    f"*{win_message.center(max_len-2)}*\n\r"
                    f"*{password_message.center(max_len-2)}*\n\r"
                    f"{border}\n\r"
                )

                # --- LAUNCH MATCHING GAME ---
                await safe_write(writer, reader, f"\n\r{ANSI_CYAN}Secondary System Detected... \n\rLaunching C64 Match Mini-Game!{ANSI_RESET}\n\r")
                await asyncio.sleep(2)

                await run_matching_game(reader, writer, term_cols=term_cols, term_rows=term_rows)

                break

            elif guess.strip().lower() in chosen_screen_words:
                likeness = get_likeness(guess.strip().lower(), password)
                if not await safe_write(writer, reader,
                    f"\n\rPassword not correct. \n\r"
                    f"[{likeness}/{len(password)}] letters correct.\n\r"
                ): break
                guess_history.append((guess.strip().lower(), likeness))
                attempts_made += 1
            else:
                if not await safe_write(writer, reader, f"\n\rPassword not recognized. Not in the list.{ANSI_RESET}\n\r"): break
                attempts_made += 1

            if is_connection_alive(writer, reader):
                await asyncio.sleep(2)

        if attempts_made == total_attempts and is_connection_alive(writer, reader):
            fail_message_1 = "Attempts exhausted!"
            password_message = f"The password was: {password}"
            fail_message_2 = "Terminal locked."
            max_len = max(len(fail_message_1), len(password_message), len(fail_message_2)) + 4
            border = '*' * max_len

            await safe_write(writer, reader,
                f"\n\r"
                f"{border}\n\r"
                f"*{fail_message_1.center(max_len-2)}*\n\r"
                f"*{password_message.center(max_len-2)}*\n\r"
                f"*{fail_message_2.center(max_len-2)}*\n\r"
                f"{border}\n\r"
            )

        if is_connection_alive(writer, reader):
            await safe_write(writer, reader, "\n\rThank you for playing. Goodbye!\n\r")

    except Exception as e:
        print(f"Unexpected error in the session: {e}")
    finally:
        try:
            if not writer.is_closing():
                writer.close()
        except Exception as e:
            print(f"Error during writer closing: {e}")

        print("Session ended.")

async def main():
    """Avvia il server telnet e lo mantiene in esecuzione."""
    print("Starting RobCo Terminal server on port 6023...")
    print(f"Symbol pool: {len(SYMBOLS)} symbols available")

    if OPENAI_CLIENT:
        print("OpenAI client initialized successfully.")
    else:
        print("WARNING: OpenAI client not available. Set OPENAI_API_KEY to enable AI chat.")

    server = await telnetlib3.create_server(
        port=6023,
        shell=handle_telnet,
        encoding='utf-8'
    )

    print("Server started! Listening on port 6023")
    print("Press Ctrl+C to stop the server")

    try:
        await server.serve_forever()
    except asyncio.CancelledError:
        print("\nThe server was interrupted. Shutting down...")
    except KeyboardInterrupt:
        print("\nKeyboard interruption detected. Shutting down the server...")
    finally:
        print("Closing the server...")
        server.close()
        await server.wait_closed()
        print("Server closed.")

async def handle_camera_test(reader, writer):
    """Minimal telnet handler that jumps straight to the camera stream."""
    term_cols, term_rows = await resolve_terminal_size(reader, writer, mode='test')
    print(f"[camera-test] resolved size: {term_cols}x{term_rows}")
    await safe_write(writer, reader, f"{ANSI_CYAN}[CAMERA TEST MODE]{ANSI_RESET}\r\n")
    await asyncio.sleep(0.5)

    # Ask how long the session should last
    test_duration = CAMERA_DURATION_SECONDS
    if not await safe_write(writer, reader,
        f"{ANSI_CYAN}Camera duration in seconds (default {CAMERA_DURATION_SECONDS}): {ANSI_RESET}"
    ): return
    duration_input = await safe_readline(reader, writer)
    if duration_input is None: return
    if duration_input.strip():
        try:
            test_duration = max(1, int(duration_input.strip()))
        except ValueError:
            await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid input, using default ({CAMERA_DURATION_SECONDS}s).{ANSI_RESET}\r\n")

    await stream_camera_to_telnet(reader, writer, cols=term_cols if term_cols > 0 else None, rows=term_rows if term_rows > 0 else None, show_fps=True, duration=test_duration)
    await safe_write(writer, reader, "\r\nCamera test complete. Goodbye!\r\n")
    try:
        if not writer.is_closing():
            writer.close()
    except Exception:
        pass


def frame_to_matrix_rain(frame, cols, rows, rain_state, c64_mode=False):
    """Convert frame to matrix rain effect — bright pixels show as rain chars,
    dark pixels show as fading rain. rain_state is mutated each frame.
    c64_mode=True uses only basic single-attribute ANSI codes safe for C64/Ultimate Term."""

    import random

    resized = cv2.resize(frame, (cols, rows))
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

    # Initialise rain columns if needed
    if not rain_state:
        for c in range(cols):
            rain_state[c] = {
                'head': random.randint(0, rows),
                'speed': random.uniform(0.3, 1.0),
                'frac': random.uniform(0, rows),
                'trail': random.randint(3, 10),
            }

    # Advance rain heads
    for c in range(cols):
        col = rain_state[c]
        col['frac'] += col['speed']
        if col['frac'] >= rows:
            col['frac'] = 0
            col['speed'] = random.uniform(0.3, 1.0)
            col['trail'] = random.randint(3, 10)
        col['head'] = int(col['frac'])

    def brightness_to_char(brightness):
        """Map pixel brightness to a character — denser chars for brighter pixels."""
        idx = int(brightness / 255 * (len(MATRIX_CHARS) - 1))
        return MATRIX_CHARS[idx]

    lines = []
    for r in range(rows):
        if c64_mode:
            # C64 mode: only \x1b[37m (white) and \x1b[32m (green), no resets.
            # Face (bright pixels) = white and dense chars — the hero.
            # Rain = dim green — atmospheric, secondary.
            line = ''
            current_color = None
            for c in range(cols):
                brightness = gray[r, c]
                col = rain_state[c]
                head = col['head']
                trail = col['trail']
                dist_from_head = (r - head) % rows
                ch = brightness_to_char(brightness)
                rain_ch = random.choice(MATRIX_RAIN_CHARS)

                if brightness > 80:
                    # Bright camera pixel — bright green, dense char (face shines through)
                    desired = '\x1b[32m'
                    char = ch
                elif dist_from_head == 0:
                    # Raindrop head — white
                    desired = '\x1b[37m'
                    char = rain_ch
                elif dist_from_head < trail:
                    # Trail — green
                    desired = '\x1b[32m'
                    char = rain_ch
                else:
                    desired = None
                    char = ' '

                if desired is not None and desired != current_color:
                    line += desired
                    current_color = desired
                line += char
        else:
            # Full ANSI mode
            # Face (bright pixels) = bold white — the hero.
            # Rain = dim green — atmospheric, secondary.
            line = ''
            for c in range(cols):
                brightness = gray[r, c]
                col = rain_state[c]
                head = col['head']
                trail = col['trail']
                dist_from_head = (r - head) % rows
                ch = brightness_to_char(brightness)
                rain_ch = random.choice(MATRIX_RAIN_CHARS)

                if brightness > 80:
                    # Bright camera pixel — bold green, dense char
                    line += f"\x1b[1;32m{ch}\x1b[0m"
                elif dist_from_head == 0:
                    # Raindrop head — white
                    line += f"\x1b[1;37m{rain_ch}\x1b[0m"
                elif dist_from_head < trail:
                    # Trail — dim green
                    line += f"\x1b[2;32m{rain_ch}\x1b[0m"
                else:
                    line += ' '

        lines.append(line)

    return lines


async def stream_matrix_rain_to_telnet(reader, writer, cols=None, rows=None, show_fps=False, duration=None, c64_mode=False):
    """Stream matrix digital rain with camera face overlay to telnet client."""

    peername = writer.get_extra_info('peername', default=('unknown', 0))
    client_addr = f"{peername[0]}:{peername[1]}"

    if cols is None or rows is None:
        detected_cols = writer.get_extra_info('cols', default=0)
        detected_rows = writer.get_extra_info('rows', default=0)
        cols = detected_cols if detected_cols > 0 else 40
        rows = detected_rows if detected_rows > 0 else 25
        rows = max(rows - 2, 10)
    cols = max(cols - 1, 1)
    mode_label = "C64" if c64_mode else "full"
    print(f"[{client_addr}] Matrix rain stream: {cols}x{rows} ({mode_label} ANSI)")

    # Intro
    if not await safe_write(writer, reader,
        f"\r\n{ANSI_GREEN}{ANSI_BOLD}"
        f"\r\n+-------------------------------+"
        f"\r\n|   INITIATING NEURAL SCAN      |"
        f"\r\n|   MATRIX PROTOCOL ACTIVE      |"
        f"\r\n+-------------------------------+"
        f"{ANSI_RESET}\r\n"
    ): return
    await asyncio.sleep(1.5)

    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        await safe_write(writer, reader,
            f"\r\n{ANSI_YELLOW}[CAMERA OFFLINE - SCAN ABORTED]{ANSI_RESET}\r\n"
        )
        return

    if not await safe_write(writer, reader, '\x1b[2J\x1b[H'):
        cap.release()
        return

    duration = duration if duration is not None else CAMERA_DURATION_SECONDS
    start_time = time.time()
    frame_count = 0
    fps_last_time = time.time()
    current_fps = 0.0
    rain_state = {}  # per-column rain state, mutated each frame

    try:
        while time.time() - start_time < duration:
            if not is_connection_alive(writer, reader):
                break

            frame_start = time.time()

            ret, frame = await asyncio.get_event_loop().run_in_executor(None, cap.read)
            if not ret:
                break

            frame = cv2.flip(frame, 1)
            lines = frame_to_matrix_rain(frame, cols, rows, rain_state, c64_mode=c64_mode)

            output = '\x1b[H'
            for line in lines:
                output += line + '\r\n'

            remaining = max(0, duration - int(time.time() - start_time))
            if show_fps:
                output += f"{ANSI_YELLOW}{ANSI_BOLD}** {remaining}s | FPS: {current_fps:.1f} **{ANSI_RESET}"
            else:
                output += f"{ANSI_GREEN}{ANSI_BOLD}** NEURAL SCAN... {remaining}s **{ANSI_RESET}"

            if not await safe_write(writer, reader, output):
                break

            frame_count += 1
            now = time.time()
            elapsed = now - fps_last_time
            if elapsed >= 1.0:
                current_fps = frame_count / elapsed
                frame_count = 0
                fps_last_time = now
                if show_fps:
                    print(f"[{client_addr}] [{cols}x{rows}] Matrix FPS: {current_fps:.1f}")

            await asyncio.sleep(0.1)

    finally:
        if show_fps:
            print(f"[{client_addr}] [{cols}x{rows}] Matrix stream ended. Final FPS: {current_fps:.1f}")
        cap.release()

    # Outro
    if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): return
    await safe_write(writer, reader,
        f"{ANSI_GREEN}{ANSI_BOLD}"
        f"\r\n+-------------------------------+"
        f"\r\n|   NEURAL SCAN COMPLETE        |"
        f"\r\n|   IDENTITY PATTERN LOGGED     |"
        f"\r\n+-------------------------------+"
        f"{ANSI_RESET}\r\n"
    )
    await asyncio.sleep(2)


async def handle_matrix_test(reader, writer):
    """Minimal telnet handler for matrix rain + camera test.
    Asks if running on C64 — if yes, uses 40x25 and C64-safe ANSI codes.
    If no, detects terminal size via NAWS and uses full ANSI codes."""

    await safe_write(writer, reader, f"{ANSI_GREEN}[MATRIX TEST MODE]{ANSI_RESET}\r\n")
    await asyncio.sleep(0.3)

    # Ask if C64
    if not await safe_write(writer, reader,
        f"{ANSI_CYAN}Are you connecting from a C64? (y/n): {ANSI_RESET}"
    ): return
    c64_answer = await safe_readline(reader, writer)
    if c64_answer is None: return
    c64_mode = c64_answer.strip().lower() == 'y'

    if c64_mode:
        term_cols = 39
        term_rows = 24
        print(f"Matrix test — C64 mode, hardcoded 39x24, safe ANSI")
    else:
        term_cols, term_rows = await resolve_terminal_size(reader, writer, mode='test')
        print(f"Matrix test — resolved size: {term_cols}x{term_rows}, full ANSI")

    # Ask duration
    test_duration = CAMERA_DURATION_SECONDS
    if not await safe_write(writer, reader,
        f"{ANSI_CYAN}Duration in seconds (default {CAMERA_DURATION_SECONDS}): {ANSI_RESET}"
    ): return
    duration_input = await safe_readline(reader, writer)
    if duration_input is None: return
    if duration_input.strip():
        try:
            test_duration = max(1, int(duration_input.strip()))
        except ValueError:
            await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid, using default ({CAMERA_DURATION_SECONDS}s).{ANSI_RESET}\r\n")

    await stream_matrix_rain_to_telnet(reader, writer,
        cols=term_cols,
        rows=term_rows,
        show_fps=True,
        duration=test_duration,
        c64_mode=c64_mode
    )
    await safe_write(writer, reader, "\r\nMatrix test complete. Goodbye!\r\n")
    try:
        if not writer.is_closing():
            writer.close()
    except Exception:
        pass



async def stream_overlay_test(reader, writer, cols, rows, duration=10):
    """Camera as background, sample game text overlaid on top using cursor positioning."""

    peername = writer.get_extra_info('peername', default=('unknown', 0))
    client_addr = f"{peername[0]}:{peername[1]}"
    print(f"[{client_addr}] Overlay test: {cols}x{rows}")

    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        await safe_write(writer, reader,
            f"\r\n{ANSI_YELLOW}[CAMERA OFFLINE]{ANSI_RESET}\r\n"
        )
        return

    if not await safe_write(writer, reader, '\x1b[2J\x1b[H'):
        cap.release()
        return

    # Sample game text to overlay — mimics the real game layout
    game_lines = [
        "RobCo Industries (TM) Termlink",
        "Enter Password Now.",
        "",
        "0xF4A0 holding healing",
        "0xF4B0 traders lending",
        "0xF4C0 physics options",
        "0xF4D0 bandits winding",
        "0xF4E0 driving barrens",
        "",
        "Attempts remaining: 4",
        "> _",
    ]

    start_time = time.time()
    frame_count = 0
    fps_last_time = time.time()
    current_fps = 0.0

    try:
        while time.time() - start_time < duration:
            if not is_connection_alive(writer, reader):
                break

            ret, frame = await asyncio.get_event_loop().run_in_executor(None, cap.read)
            if not ret:
                break

            frame = cv2.flip(frame, 1)

            # Render camera frame as dim green background
            resized = cv2.resize(frame, (cols, rows))
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

            output = '\x1b[H'
            for row in gray:
                line = '\x1b[2;32m'  # dim green for background
                for brightness in row:
                    idx = int(brightness / 255 * (len(MATRIX_CHARS) - 1))
                    line += MATRIX_CHARS[idx]
                output += line + '\r\n'

            # Overdraw game text using cursor positioning
            # Place game text starting at row 2, col 2
            for i, game_line in enumerate(game_lines):
                row_pos = i + 2
                if row_pos >= rows:
                    break
                # Move cursor to position, write bright white text
                output += f"\x1b[{row_pos};2H{ANSI_WHITE}{ANSI_BOLD}{game_line}{ANSI_RESET}"

            # FPS line at bottom
            remaining = max(0, duration - int(time.time() - start_time))
            current_fps_str = f"{current_fps:.1f}"
            output += f"\x1b[{rows};2H{ANSI_YELLOW}{ANSI_BOLD}** {remaining}s | FPS: {current_fps_str} **{ANSI_RESET}"

            if not await safe_write(writer, reader, output):
                break

            frame_count += 1
            now = time.time()
            elapsed = now - fps_last_time
            if elapsed >= 1.0:
                current_fps = frame_count / elapsed
                frame_count = 0
                fps_last_time = now
                print(f"[{client_addr}] [{cols}x{rows}] Overlay FPS: {current_fps:.1f}")

            await asyncio.sleep(0.1)

    finally:
        cap.release()

    if not await safe_write(writer, reader, '\x1b[2J\x1b[H'): return
    await safe_write(writer, reader, f"{ANSI_GREEN}Overlay test complete.{ANSI_RESET}\r\n")
    await asyncio.sleep(1)


async def handle_overlay_test(reader, writer):
    """Telnet handler for overlay test mode."""
    term_cols, term_rows = await resolve_terminal_size(reader, writer, mode='test')
    print(f"Overlay test — resolved: {term_cols}x{term_rows}")

    await safe_write(writer, reader, f"{ANSI_CYAN}[OVERLAY TEST MODE]{ANSI_RESET}\r\n")
    await asyncio.sleep(0.3)

    test_duration = 30
    if not await safe_write(writer, reader,
        f"{ANSI_CYAN}Duration in seconds (default 30): {ANSI_RESET}"
    ): return
    duration_input = await safe_readline(reader, writer)
    if duration_input is None: return
    if duration_input.strip():
        try:
            test_duration = max(1, int(duration_input.strip()))
        except ValueError:
            await safe_write(writer, reader, f"{ANSI_YELLOW}Invalid, using 30s.{ANSI_RESET}\r\n")

    await stream_overlay_test(reader, writer,
        cols=max(term_cols - 1, 1),
        rows=max(term_rows - 2, 10),
        duration=test_duration
    )
    await safe_write(writer, reader, "\r\nGoodbye!\r\n")
    try:
        if not writer.is_closing():
            writer.close()
    except Exception:
        pass


async def main_overlay_test():
    """Start telnet server for overlay test."""
    print("Starting RobCo OVERLAY TEST server on port 6023...")
    print("Connect with: telnet localhost 6023")
    print("Press Ctrl+C to stop.\n")

    server = await telnetlib3.create_server(
        port=6023,
        shell=handle_overlay_test,
        encoding='utf-8'
    )

    try:
        await server.serve_forever()
    except (asyncio.CancelledError, KeyboardInterrupt):
        print("\nShutting down overlay test server...")
    finally:
        server.close()
        await server.wait_closed()
        print("Server closed.")

async def main_matrix_test():
    """Start a minimal telnet server for matrix rain test."""
    print("Starting RobCo MATRIX TEST server on port 6023...")
    print("Connect with: telnet localhost 6023")
    print("Press Ctrl+C to stop.\n")

    server = await telnetlib3.create_server(
        port=6023,
        shell=handle_matrix_test,
        encoding='utf-8'
    )

    try:
        await server.serve_forever()
    except (asyncio.CancelledError, KeyboardInterrupt):
        print("\nShutting down matrix test server...")
    finally:
        server.close()
        await server.wait_closed()
        print("Server closed.")

async def main_camera_test():
    """Start a minimal telnet server that goes straight to the camera stream."""
    print("Starting RobCo CAMERA TEST server on port 6023...")
    print("Connect with: telnet localhost 6023")
    print("Press Ctrl+C to stop.\n")

    server = await telnetlib3.create_server(
        port=6023,
        shell=handle_camera_test,
        encoding='utf-8'
    )

    try:
        await server.serve_forever()
    except (asyncio.CancelledError, KeyboardInterrupt):
        print("\nShutting down camera test server...")
    finally:
        server.close()
        await server.wait_closed()
        print("Server closed.")


# =============================================================================
# CAMERA BACKGROUND MODE (--camera-bg)
# Camera runs as background task, game text overlaid with cursor positioning
# =============================================================================

async def camera_bg_task(writer, reader, cols, rows, stop_event, pause_event, get_overlay=None):
    """Background task: continuously renders camera frames as dim green ASCII.
    After each frame, calls get_overlay() to get game text and writes it on top.
    pause_event pauses camera writes during keyboard input only."""

    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        return

    try:
        while not stop_event.is_set():
            if pause_event.is_set():
                await asyncio.sleep(0.05)
                continue

            if not is_connection_alive(writer, reader):
                break

            ret, frame = await asyncio.get_event_loop().run_in_executor(None, cap.read)
            if not ret:
                break

            frame = cv2.flip(frame, 1)

            # If input is active, only render camera rows above the input line
            input_pos = getattr(pause_event, '_input_pos', None)
            safe_rows = (input_pos[0] - 2) if input_pos else rows
            safe_rows = max(1, min(safe_rows, rows))

            resized = cv2.resize(frame, (cols, safe_rows))
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

            output = '\x1b[H'
            for r in gray:
                line = '\x1b[2;32m'
                for brightness in r:
                    idx = int(brightness / 255 * (len(MATRIX_CHARS) - 1))
                    line += MATRIX_CHARS[idx]
                output += line + '\r\n'

            # Append current game overlay on top of camera frame
            if get_overlay is not None:
                output += get_overlay()
            elif hasattr(pause_event, '_cam_overlay') and pause_event._cam_overlay:
                output += pause_event._cam_overlay

            # If there's an active input position, render input buffer and reposition cursor
            if input_pos:
                row_i, col_i = input_pos
                input_buf = getattr(pause_event, '_input_buf', '') or ''
                # Render: prompt static text already in overlay; just redraw the typed buffer + cursor
                output += f'\x1b[{row_i};{col_i}H\x1b[1;37m{input_buf} \x1b[{row_i};{col_i + len(input_buf)}H'

            try:
                if is_connection_alive(writer, reader):
                    writer.write(output)
                    await writer.drain()
            except (OSError, IOError, ConnectionResetError, BrokenPipeError):
                break

            await asyncio.sleep(0.1)
    finally:
        cap.release()


def cam_pos(row, col, text, color=None):
    """Return ANSI string to position cursor and write text in given color."""
    color_code = color or f'\x1b[1;37m'  # default: bold white
    return f'{color_code}\x1b[{row};{col}H{text}\x1b[0m'


async def safe_readline_cam(reader, writer, row, col, cols, pause_event):
    """Read input with echo at a specific cursor position.
    Camera keeps running — each frame redraws overlay+input_buf then repositions cursor."""
    pause_event._input_pos = (row, col)
    try:
        input_buffer = ""
        pause_event._input_buf = input_buffer
        writer.write(f'\x1b[{row};{col}H\x1b[1;37m')
        await writer.drain()

        while True:
            char = await reader.read(1)
            if not char:
                return None
            if char == '\r' or char == '\n':
                return input_buffer.strip()
            elif char == '\b' or ord(char) == 127:
                if input_buffer:
                    input_buffer = input_buffer[:-1]
                    pause_event._input_buf = input_buffer
            elif ord(char) >= 32 and ord(char) <= 126:
                input_buffer += char
                pause_event._input_buf = input_buffer
    except (OSError, IOError, ConnectionResetError, BrokenPipeError):
        return None
    finally:
        pause_event._input_pos = None
        pause_event._input_buf = None


async def handle_telnet_cam_bg(reader, writer):
    """Full game with camera running as live background."""

    # Terminal size
    term_cols, term_rows = await resolve_terminal_size(reader, writer, mode='game')
    print(f"[cam-bg] resolved size: {term_cols}x{term_rows}")

    cam_cols = max(term_cols - 1, 1)
    cam_rows = max(term_rows - 2, 10)

    # Events to control background camera task
    stop_event  = asyncio.Event()
    pause_event = asyncio.Event()
    pause_event._cam_overlay = ''  # current game overlay string, updated by game logic

    # Clear screen
    await safe_write(writer, reader, '\x1b[2J\x1b[H')

    chosen_screen_words = random.choice(PAROLE_SCHERMATE)
    password = random.choice(chosen_screen_words)
    total_attempts = 4
    attempts_made = 0
    guess_history = []
    screen_lines = generate_game_screen(chosen_screen_words)
    num_lines = len(screen_lines)

    # Overlay state — updated by game logic, read by camera task each frame
    overlay_state = {
        'mode': 'splash',   # splash | game | win | fail | done
        'attempts_made': 0,
        'guess_history': [],
        'status_msg': '',
    }

    def build_overlay():
        """Build cursor-positioned game text to overdraw on camera frame."""
        mode = overlay_state['mode']
        out = ''

        if mode == 'splash':
            out += f"\x1b[1;1H{ANSI_CYAN}{ANSI_BOLD}######|         ##|      #####|{ANSI_RESET}"
            out += f"\x1b[2;1H{ANSI_CYAN}{ANSI_BOLD}##|--##| #####| ##|     ##|--- #####|{ANSI_RESET}"
            out += f"\x1b[3;1H{ANSI_CYAN}{ANSI_BOLD}######| ##|--##|######| ##|   ##|--##|{ANSI_RESET}"
            out += f"\x1b[4;1H{ANSI_CYAN}{ANSI_BOLD}##|--##|##|  ##|##|--##|##|   ##|  ##|{ANSI_RESET}"
            out += f"\x1b[5;1H{ANSI_CYAN}{ANSI_BOLD}##|  ##| #####| ######|  #####|#####|{ANSI_RESET}"
            out += f"\x1b[6;1H{ANSI_CYAN}{ANSI_BOLD}--   --  -----  ------   ----- -----{ANSI_RESET}"
            out += f"\x1b[7;1H{ANSI_YELLOW}      Industries Terminal Systems{ANSI_RESET}"
            out += f"\x1b[9;1H{ANSI_WHITE}{ANSI_BOLD}      TERMINAL HACKING SYSTEM v2.1.7{ANSI_RESET}"
            out += f"\x1b[10;1H{ANSI_WHITE}{ANSI_BOLD}      Copyright 2287 RobCo Industries{ANSI_RESET}"
            out += f"\x1b[12;1H{ANSI_GREEN}        * AUTHORIZED ACCESS ONLY *{ANSI_RESET}"
            out += f"\x1b[14;1H{ANSI_CYAN}      +---------------------------+{ANSI_RESET}"
            out += f"\x1b[15;1H{ANSI_CYAN}      | Press any key to continue |{ANSI_RESET}"
            out += f"\x1b[16;1H{ANSI_CYAN}      +---------------------------+{ANSI_RESET}"

        elif mode in ('game', 'win', 'fail'):
            out += f"\x1b[1;1H{ANSI_CYAN}{ANSI_BOLD}RobCo Industries (TM) Termlink Protocol{ANSI_RESET}"
            out += f"\x1b[2;1H{ANSI_WHITE}{ANSI_BOLD}Enter Password Now.{ANSI_RESET}"
            am = overlay_state['attempts_made']
            gh = overlay_state['guess_history']
            for i, line in enumerate(screen_lines):
                attempt_display = ""
                if i >= num_lines - total_attempts:
                    ai = i - (num_lines - total_attempts)
                    if ai < len(gh):
                        gw, lk = gh[ai]
                        attempt_display = f"{gw} ({lk}/{len(password)})"
                out += f"\x1b[{4+i};1H{ANSI_GREEN}{line:<25}{attempt_display}{ANSI_RESET}"
            attempts_row = 4 + num_lines + 1
            out += f"\x1b[{attempts_row};1H{ANSI_WHITE}Attempts remaining: {total_attempts - am}{ANSI_RESET}"
            prompt_row = attempts_row + 1
            out += f"\x1b[{prompt_row};1H{ANSI_YELLOW}Enter password (or '.' to exit): {ANSI_RESET}"
            msg = overlay_state['status_msg']
            if msg:
                out += f"\x1b[{prompt_row+2};1H{msg}"

        elif mode == 'done':
            # Matching game / AI chat phases manage their own overlay via pause_event._cam_overlay
            out += getattr(pause_event, '_cam_overlay', '')

        return out

    # Start camera background with overlay callback
    bg_task = asyncio.create_task(
        camera_bg_task(writer, reader, cam_cols, cam_rows, stop_event, pause_event, get_overlay=build_overlay)
    )

    print(f"[cam-bg] New connection. Password: {password}")

    # Compute prompt_row for input positioning (same formula as in build_overlay)
    attempts_row = 4 + num_lines + 1
    prompt_row = attempts_row + 1

    try:
        # Show splash — camera runs freely with splash overlay
        overlay_state['mode'] = 'splash'
        # Ring the bell once when splash appears — small delay to ensure connection is ready
        await asyncio.sleep(0.3)
        try:
            writer.write('\x07')
            await writer.drain()
        except Exception:
            pass
        while is_connection_alive(writer, reader):
            try:
                char = await reader.read(1)
                if char:
                    break
            except (OSError, IOError, ConnectionResetError, BrokenPipeError, asyncio.IncompleteReadError):
                return

        # Switch to game overlay
        overlay_state['mode'] = 'game'
        await asyncio.sleep(0.1)

        while attempts_made < total_attempts and is_connection_alive(writer, reader):
            overlay_state['attempts_made'] = attempts_made
            overlay_state['status_msg'] = ''

            # Read input — camera paused during typing
            guess = await safe_readline_cam(reader, writer, prompt_row, 35, cam_cols, pause_event)

            if guess is None: break
            if not guess: continue
            if guess.strip().lower() == '.': break

            if guess.strip().lower() == password:
                overlay_state['status_msg'] = (
                    f"\x1b[{prompt_row+2};1H{ANSI_GREEN}{ANSI_BOLD}*** ACCESS GRANTED ***{ANSI_RESET}"
                    f"\x1b[{prompt_row+3};1H{ANSI_WHITE}Password: {password}{ANSI_RESET}"
                    f"\x1b[{prompt_row+4};1H{ANSI_CYAN}Launching C64 Match Mini-Game...{ANSI_RESET}"
                )
                await asyncio.sleep(2)
                overlay_state['mode'] = 'done'
                pause_event._cam_overlay = ''
                await run_matching_game(reader, writer, term_cols=term_cols, term_rows=term_rows, cam_mode=True, stop_event=stop_event, pause_event=pause_event)
                break

            elif guess.strip().lower() in chosen_screen_words:
                likeness = get_likeness(guess.strip().lower(), password)
                guess_history.append((guess.strip().lower(), likeness))
                attempts_made += 1
                overlay_state['attempts_made'] = attempts_made
                overlay_state['guess_history'] = guess_history
                overlay_state['status_msg'] = (
                    f"\x1b[{prompt_row+2};1H{ANSI_YELLOW}Password not correct.{ANSI_RESET}"
                    f"\x1b[{prompt_row+3};1H{ANSI_YELLOW}[{likeness}/{len(password)}] letters correct.{ANSI_RESET}"
                )
                await asyncio.sleep(2)
                overlay_state['status_msg'] = ''
            else:
                attempts_made += 1
                overlay_state['attempts_made'] = attempts_made
                overlay_state['status_msg'] = (
                    f"\x1b[{prompt_row+2};1H{ANSI_YELLOW}Password not recognized.{ANSI_RESET}"
                )
                await asyncio.sleep(2)
                overlay_state['status_msg'] = ''

        if attempts_made >= total_attempts and is_connection_alive(writer, reader):
            overlay_state['status_msg'] = (
                f"\x1b[{prompt_row+2};1H{ANSI_RED}{ANSI_BOLD}*** ATTEMPTS EXHAUSTED ***{ANSI_RESET}"
                f"\x1b[{prompt_row+3};1H{ANSI_WHITE}Password was: {password}{ANSI_RESET}"
                f"\x1b[{prompt_row+4};1H{ANSI_RED}{ANSI_BOLD}TERMINAL LOCKED.{ANSI_RESET}"
            )
            await asyncio.sleep(3)

    except Exception as e:
        print(f"[cam-bg] Error: {e}")
    finally:
        stop_event.set()
        try:
            await asyncio.wait_for(bg_task, timeout=2.0)
        except asyncio.TimeoutError:
            bg_task.cancel()
        try:
            if not writer.is_closing():
                writer.close()
        except Exception:
            pass
        print("[cam-bg] Session ended.")


async def main_cam_bg():
    """Start telnet server in camera-background game mode."""
    print("Starting RobCo Terminal [CAMERA BACKGROUND MODE] on port 6023...")
    print("Connect with: telnet localhost 6023")
    print("Press Ctrl+C to stop.\n")

    server = await telnetlib3.create_server(
        port=6023,
        shell=handle_telnet_cam_bg,
        encoding='utf-8'
    )

    try:
        await server.serve_forever()
    except (asyncio.CancelledError, KeyboardInterrupt):
        print("\nShutting down...")
    finally:
        server.close()
        await server.wait_closed()
        print("Server closed.")

if __name__ == '__main__':
    try:
        if '--camera-bg' in sys.argv:
            asyncio.run(main_cam_bg())
        elif '--overlay-test' in sys.argv:
            asyncio.run(main_overlay_test())
        elif '--matrix-test' in sys.argv:
            asyncio.run(main_matrix_test())
        elif '--camera-test' in sys.argv:
            asyncio.run(main_camera_test())
        else:
            asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServer closed by user.")
    except Exception as e:
        print(f"An unexpected error occurred in the server: {e}")
        import traceback
        traceback.print_exc()
