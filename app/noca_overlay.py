"""Windows NOCA activity overlay. Read local audit facts, never intercept input."""
import ctypes
from ctypes import wintypes
from contextlib import closing
import json
from pathlib import Path
import queue
import sqlite3
import sys
import threading
import time

BLUE = '#48bfff'
AMBER = '#ffbd47'
GREEN = '#44ffac'
DARK = '#111924'
CLEAR = '#010203'


def dispatched_actions(result):
    data = result.get('data') or {}
    if not isinstance(data, dict) or data.get('replayed_result') or result.get('replayed_result'):
        return []
    return [item for item in (data.get('results') or [])
            if isinstance(item, dict) and item.get('dispatched') is True]


class Activity:
    def __init__(self, database):
        self.database = database
        self.seq = None
        self.halo_until = 0
        self.task = None
        self.running = False
        self.bounds = None
        self.until = 0
        self.label = ''
        self.color = AMBER

    def update(self, now):
        clicks = []
        with closing(sqlite3.connect(self.database.as_uri() + '?mode=ro', uri=True, timeout=.1)) as db:
            db.execute('BEGIN')
            task = db.execute("""SELECT id,status FROM tasks WHERE id GLOB 'awx-*'
                ORDER BY owner IS NOT NULL DESC, rowid DESC LIMIT 1""").fetchone()
            if self.seq is None:
                self.seq = db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]
            if not task:
                self.task = None
                self.running = False
                return clicks
            tid, status = task
            if self.task != tid:
                self.bounds = None
                self.halo_until = 0
                self.until = 0
            self.task = tid
            for seq, payload in db.execute(
                    "SELECT seq,payload FROM events WHERE seq>? AND task_id=? AND kind='audit' ORDER BY seq",
                    (self.seq, tid)):
                self.seq = seq
                event = json.loads(payload)
                tool = event.get('tool')
                phase = event.get('event')
                if phase == 'tool_started' and tool in ('computer','accessibility','zoom_screenshot'):
                    self.label, self.color, self.until = 'Observing', BLUE, now + 1.8
                if phase != 'tool_finished':
                    continue
                result = event.get('result') or {}
                if not isinstance(result, dict):
                    continue
                if tool == 'computer':
                    state = (result.get('data') or {}).get('state') or {}
                    self.bounds = (state.get('geometry') or {}).get('capture_bounds_desktop_px')
                if tool == 'computer_action':
                    for item in dispatched_actions(result):
                        name = item.get('action', 'Input')
                        self.label, self.color, self.until = name.replace('_',' ').title() + ' sent', GREEN, now + 2
                        point = (item.get('execution') or {}).get('desktop_coordinates')
                        if (name == 'click' and isinstance(point, dict)
                                and all(isinstance(point.get(k), int) for k in ('x', 'y'))):
                            self.halo_until = now + 1.5
                            clicks.append((point['x'], point['y']))
            self.running = status in ('planning', 'running')
            if not self.running and status not in ('pausing', 'awaiting_input'):
                if now >= self.halo_until:
                    self.task = None
                else:
                    self.label, self.color = 'Click sent', GREEN
            elif status == 'awaiting_input':
                self.label, self.color = 'Waiting for input', AMBER
            elif status == 'pausing':
                self.label, self.color = 'Pausing', AMBER
            elif now >= self.until:
                self.label, self.color = 'Thinking', AMBER
        return clicks


class Overlay:
    def __init__(self, root, stop):
        import tkinter as tk
        self.root = root
        self.root.withdraw()
        self.user = ctypes.windll.user32
        self.screens = []
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
                                     ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        def monitor(handle, dc, rect, data):
            r = rect.contents
            self.screens.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
            return True

        self.user.EnumDisplayMonitors(None, None, callback(monitor), 0)
        self.bars = []
        self.frames = []
        for x, y, w, h in self.screens:
            bar = self.window(x + (w - 300) // 2, y + 12, 300, 38, False)
            label = tk.Label(bar, bg=DARK, font=('Segoe UI', 10, 'bold'))
            label.pack(side='left', expand=True, fill='both')
            button = tk.Button(bar, text='STOP TASK', fg='white', bg='#af2539', relief='flat',
                               font=('Segoe UI', 9, 'bold'), command=stop, takefocus=False)
            self.bars.append((bar, label, button))
            frame = self.window(x, y, w, h, True)
            canvas = tk.Canvas(frame, highlightthickness=0, bg=CLEAR)
            canvas.pack(fill='both', expand=True)
            self.frames.append((frame, canvas))
        self.last = None

    def window(self, x, y, w, h, transparent):
        import tkinter as tk
        win = tk.Toplevel(self.root, bg=DARK)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        if transparent:
            win.attributes('-transparentcolor', CLEAR)
        win.geometry(f'{w}x{h}+{max(x, 0)}+{max(y, 0)}')
        win.update_idletasks()
        hwnd = self.user.GetParent(win.winfo_id())
        style = self.user.GetWindowLongW(hwnd, -20)
        # NOACTIVATE and TOOLWINDOW. Only the status bar receives mouse input.
        self.user.SetWindowLongW(hwnd, -20, style | 0x08000080 | (0x80020 if transparent else 0))
        self.user.SetWindowDisplayAffinity(hwnd, 0x11)
        win.placement = (hwnd, x, y, w, h)
        return win

    def show(self, win):
        hwnd, x, y, width, height = win.placement
        win.deiconify()
        win.update_idletasks()
        def place():
            if win.winfo_viewable():
                self.user.SetWindowPos(hwnd, -1, x, y, width, height, 0x0050)
        place()
        # Tk may apply its initial geometry after the first native show.
        win.after(80, place)

    def draw(self, activity):
        if not activity.task:
            if self.last:
                for win, *_ in self.frames + self.bars:
                    win.withdraw()
                self.last = None
            return
        key = (activity.task, activity.label, activity.color, activity.bounds, activity.running)
        if self.last == key:
            return
        for (x,y,w,h), (frame, canvas), (bar,label,button) in zip(self.screens, self.frames, self.bars):
            canvas.delete('edge')
            left, top, right, bottom = 0, 0, w, h
            bounds = activity.bounds
            if bounds:
                left, top = max(0, bounds['x'] - x), max(0, bounds['y'] - y)
                right = min(w, bounds['x'] + bounds['width'] - x)
                bottom = min(h, bounds['y'] + bounds['height'] - y)
            if right > left and bottom > top:
                canvas.create_rectangle(left+2, top+2, right-2, bottom-2, outline=activity.color,
                                        width=4, tags='edge')
            label.configure(text='NOCA   •   ' + activity.label, fg=activity.color)
            if activity.running:
                button.pack(side='right', fill='y', padx=3, pady=3)
            else:
                button.pack_forget()
            if self.last is None:
                self.show(frame)
                self.show(bar)
        self.last = key

    def click(self, x, y):
        for (sx,sy,w,h), (_,canvas) in zip(self.screens, self.frames):
            if sx <= x < sx+w and sy <= y < sy+h:
                self.pulse(canvas, x-sx, y-sy, 0)

    def pulse(self, canvas, x, y, step):
        radius = 12 + step * 2
        rings = [canvas.create_oval(x-radius, y-radius, x+radius, y+radius, outline=c, width=width)
                 for c, width in ((DARK, 8), (GREEN, 4))]
        def advance():
            for ring in rings:
                canvas.delete(ring)
            if step < 15:
                self.pulse(canvas, x, y, step+1)
        self.root.after(75, advance)


def main(config_path, parent_pid):
    import tkinter as tk
    import control_core
    import noca_integration as noca
    config = control_core.load_config(config_path)
    db = Path(config['StateRoot']) / 'noca' / 'agent-state' / 'tasks.sqlite3'
    parent = ctypes.windll.kernel32.OpenProcess(0x100000, False, parent_pid)
    if not parent:
        return
    ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
    try:
        root = tk.Tk()
    except tk.TclError:
        return
    activity = Activity(db)
    messages = queue.Queue()
    stopping = None

    def stop():
        nonlocal stopping
        if not activity.task or not activity.running or stopping:
            return
        stopping = activity.task
        def send(tid):
            try:
                noca.control_task(config, {}, tid, 'stop')
                messages.put((tid, True))
            except Exception:
                messages.put((tid, False))
        threading.Thread(target=send, args=(stopping,), daemon=True).start()

    overlay = Overlay(root, stop)
    def poll():
        nonlocal stopping
        if ctypes.windll.kernel32.WaitForSingleObject(parent, 0) != 258:
            root.destroy()
            return
        now = time.monotonic()
        try:
            clicks = activity.update(now) if db.exists() else []
            if stopping != activity.task or not activity.running:
                stopping = None
            while not messages.empty():
                tid, ok = messages.get_nowait()
                if tid == activity.task and not ok:
                    stopping = None
                    activity.label, activity.color, activity.until = 'Stop failed', AMBER, now+3
            if stopping:
                activity.label, activity.color = 'Stopping', AMBER
            overlay.draw(activity)
            for point in clicks:
                overlay.click(*point)
        except (sqlite3.Error, ValueError, OSError, TypeError, AttributeError, KeyError):
            if activity.task:
                activity.label, activity.color = 'Status unavailable', AMBER
                overlay.draw(activity)
        root.after(200 if activity.task else 900, poll)
    poll()
    root.mainloop()


if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]))
