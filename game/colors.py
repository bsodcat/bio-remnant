"""The palette. Everything is an (r, g, b) tuple so it can go straight into tcod calls or numpy."""

WHITE = (230, 230, 225)
GREY = (140, 145, 150)
DARK_GREY = (70, 74, 80)
BLACK = (0, 0, 0)

# UI chrome: a dirty, industrial CRT look
UI_BG = (6, 10, 12)
UI_FRAME = (60, 110, 100)
UI_FRAME_HI = (120, 220, 190)
UI_TEXT = (170, 215, 200)
UI_DIM = (80, 120, 110)
UI_TITLE = (210, 255, 235)
UI_SELECT_BG = (25, 70, 60)
UI_SELECT_FG = (230, 255, 245)
UI_DISABLED = (60, 70, 70)

# terminals are amber phosphor
TERM_BG = (14, 9, 2)
TERM_FG = (255, 176, 60)
TERM_DIM = (130, 85, 25)
TERM_HI = (255, 220, 150)

# status
HP = (200, 50, 50)
STAMINA = (220, 190, 60)
BREATH = (90, 170, 230)
NOISE = (240, 140, 60)
VISIBLE = (230, 230, 120)
GOOD = (90, 220, 120)
BAD = (230, 70, 60)
WARN = (240, 190, 60)
INFO = (120, 190, 230)

# keycard / lock colours
AMBER = (240, 160, 40)
RED = (230, 50, 50)
GREEN = (80, 210, 110)
CYAN = (70, 210, 220)
VIOLET = (170, 110, 230)

# creatures
ALIEN = (150, 230, 120)
DRONE = (200, 200, 255)
PLAYER = (255, 255, 255)

# message log
MSG_DEFAULT = (190, 200, 200)
MSG_ALERT = (255, 90, 70)
MSG_SOUND = (200, 160, 255)
MSG_ITEM = (130, 220, 255)
MSG_STORY = (255, 210, 120)
MSG_SYSTEM = (120, 150, 150)
MSG_GOOD = (110, 230, 140)

# map memory tint and alarm tint
MEMORY = (30, 45, 70)
ALARM = (255, 30, 20)
