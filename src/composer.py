"""
Composer for 3ds Max  (a0.011)

Floating Qt panel that helps to compose a shot:
  - composition grids drawn over the viewport inside the render frame
    (rule of thirds, golden ratio, diagonals, golden triangle, golden spiral,
    dynamic symmetry, centre cross, custom divisions, crop to another format)
  - hints from the camera the viewport looks through: tilted horizon,
    converging verticals, lens, height -- with buttons that fix them (undoable)
  - hints for the selected objects: how far each is from the nearest line
    and power point of the grids on show, in scene units, with buttons that
    move it there along the floor (undoable) and marks on the viewport
  - optional, with the user's own API key of Claude, ChatGPT, Gemini, Grok
    or OpenRouter: a deep review of a finished render -- a score, what works,
    what to change and where, with numbered pins over the viewport.
    Everything else works without a key.
  - a check of the frame as a whole, on demand: objects its edges cut or
    touch, and how the objects weigh left against right
  - follows the 3ds Max UI theme (dark / light)
  - interface in English, Ukrainian or Russian (button in the title bar)

Works with PySide2 (3ds Max 2021 - 2024) and PySide6 (3ds Max 2025+).
"""

# python.ExecuteFile runs every script in the one shared __main__ namespace.
# Another AD Tools panel started later would replace this panel's functions
# under it. So when run that way this file loads itself again as a module of
# its own and hands __main__ back as it found it -- see the end of the file
# (same as Backdrop and Layer Manager).
_SHARED = dict(globals()) if __name__ == "__main__" else None
MODULE_NAME = "adtools_composer"

import datetime
import hashlib
import json
import math
import os
import re
import threading

try:                                     # 3ds Max 2025+
    from PySide6 import QtCore, QtGui, QtWidgets, QtSvg
except ImportError:                         # 3ds Max 2021 - 2024
    from PySide2 import QtCore, QtGui, QtWidgets, QtSvg

import pymxs
import qtmax
from pymxs import runtime as rt

VERSION = "a0.011"
# Render review: one call of the Claude Messages API (platform.claude.com/docs).
# 3ds Max ships no Anthropic SDK and the panel is one file, so it is plain HTTPS.
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"
REVIEW_MODEL = "claude-opus-5-5"
# If the model declines a picture, the API re-runs the request on another one.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# The services a review can be asked of: id, name, default model, endpoint,
# and how its API keys begin (only to pick the service when a key is pasted;
# the user can always choose another). Request and answer shapes are in
# review_request() / review_text(), each from the service's own documentation
# (read 2026-11-30): Anthropic Messages API; OpenAI, xAI and OpenRouter all
# speak the Responses API; Gemini's generateContent.
PROVIDERS = (
    ("anthropic", "Anthropic Claude", REVIEW_MODEL, API_URL, ("sk-ant-",)),
    ("openai", "OpenAI ChatGPT", "gpt-6.2-astra", "https://api.openai.com/v1/responses",
     ("sk-proj-", "sk-")),
    ("gemini", "Google Gemini", "gemini-4-carbon",
     "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
     ("AIza",)),
    ("xai", "xAI Grok", "grok-4.7", "https://api.x.ai/v1/responses", ("xai-",)),
    ("openrouter", "OpenRouter", "google/gemini-3-flash-preview",
     "https://openrouter.ai/api/v1/responses", ("sk-or-",)),
)
PROVIDER_IDS = tuple(p[0] for p in PROVIDERS)
REVIEW_MAX_EDGE = 2048                     # the render is scaled down to this before sending
REVIEW_TIMEOUT = 240                        # seconds
MAX_ISSUES = 6
LANGUAGES = ("English", "Russian", "Ukrainian", "German", "French", "Spanish")
# How the list of the panel shows them: short, the name is in the tooltip.
LANGUAGE_CODES = {"English": "EN", "Russian": "RU", "Ukrainian": "UK", "German": "DE",
                  "French": "FR", "Spanish": "ES"}
IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.tif *.tiff *.bmp *.tga)"
CROP_MIN = 20                               # the crop can shrink to this share of its size, %
MAX_SUBJECTS = 4                            # objects hinted at once
ON_LINE = 0.004                             # share of the frame still taken as "on the line"
MARK_COLOR = "#2cc6ea"
OBJECT_NAME = "ADToolsComposer"
OVERLAY_NAME = "ADToolsComposerOverlay"
FOLLOW_INTERVAL_MS = 150
CAMERA_POLL_MS = 500                        # 3ds Max has no cheap "camera changed" event
LEVEL_EPS = 0.05                            # degrees still taken as level
DELIBERATE_PITCH = 15.0                     # looking further up or down is a chosen angle
# "Correct the verticals automatically" switch of a camera, by class:
# CoronaCam / Physical (showProperties in 3ds Max 2024 and 2026).
AUTO_TILT_PROPS = ("autoVerticalTilt", "auto_vertical_tilt_correction")

Qt = QtCore.Qt
PHI = (1.0 + math.sqrt(5.0)) / 2.0          # 1.618...

# key, title, default colour, number of variants (flips), tooltip
GRIDS = (
    ("thirds", "Rule of thirds", "#ffd60a", 1, "Two lines each way at 1/3 and 2/3"),
    ("phi", "Golden ratio", "#ff8a1f", 1, "Two lines each way at 0.382 and 0.618"),
    ("diagonals", "Diagonals", "#ff453a", 1, "Corner to corner"),
    ("triangle", "Golden triangle", "#30d5a8", 2,
     "A diagonal with perpendiculars from the other two corners"),
    ("spiral", "Golden spiral", "#ffffff", 4,
     "Spiral of the golden rectangle, kept in proportion inside the frame"),
    ("dynamic", "Dynamic symmetry", "#bf7bff", 1,
     "Both diagonals with their reciprocals"),
    ("cross", "Center cross", "#4da3ff", 1, "The middle of the frame"),
    ("custom", "Custom grid", "#34d058", 1, "Your own number of divisions"),
    ("crop", "Crop", "#e7e9ec", 1, "How the frame crops to another format"),
)
GRID_KEYS = tuple(g[0] for g in GRIDS)
CROPS = (("1:1", 1.0), ("4:5", 0.8), ("5:4", 1.25), ("3:2", 1.5), ("2:3", 2.0 / 3.0),
         ("16:9", 16.0 / 9.0), ("9:16", 9.0 / 16.0), ("2.39:1", 2.39))


# ---------------------------------------------------------------------------
# Interface languages. English is the text in the code; tr() looks the other
# two up by it. Every text is made when the panel is built, so switching the
# language opens the panel anew (see set_ui_language).
# ---------------------------------------------------------------------------
UI_LANGUAGES = (("en", "English"), ("uk", "Українська"), ("ru", "Русский"))
LANG = "en"

TR = {
    "ru": {
        # grids
        "Rule of thirds": "Правило третей",
        "Golden ratio": "Золотое сечение",
        "Diagonals": "Диагонали",
        "Golden triangle": "Золотой треугольник",
        "Golden spiral": "Золотая спираль",
        "Dynamic symmetry": "Динамическая симметрия",
        "Center cross": "Центральный крест",
        "Custom grid": "Своя сетка",
        "Crop": "Кроп",
        "Two lines each way at 1/3 and 2/3": "По две линии на 1/3 и 2/3",
        "Two lines each way at 0.382 and 0.618": "По две линии на 0.382 и 0.618",
        "Corner to corner": "Из угла в угол",
        "A diagonal with perpendiculars from the other two corners":
            "Диагональ и перпендикуляры к ней из двух других углов",
        "Spiral of the golden rectangle, kept in proportion inside the frame":
            "Спираль золотого прямоугольника, вписана в кадр без искажений",
        "Both diagonals with their reciprocals": "Обе диагонали и перпендикуляры к ним из углов",
        "The middle of the frame": "Середина кадра",
        "Your own number of divisions": "Своё число делений",
        "Centre": "По центру",
        "Put the crop back in the middle of the frame.\n"
        "To move it, drag its outline on the viewport.":
            "Вернуть кроп в середину кадра.\n"
            "Чтобы сдвинуть его, тяните за рамку кропа на вьюпорте.",
        "How the frame crops to another format": "Как кадр обрежется под другой формат",
        "Grids": "Сетки",
        "All off": "Выключить все",
        "Take every grid off the viewport": "Убрать все сетки с вьюпорта",
        "Opacity": "Прозрачность",
        "Line": "Линия",
        "Colour of the lines": "Цвет линий",
        "Flip": "Перевернуть",
        "Format the frame is cropped to": "Формат, под который обрезается кадр",
        "Lines across the width": "Линий по ширине",
        "Lines across the height": "Линий по высоте",
        "Size": "Размер",
        "Size of the crop: make it smaller to see how the shot could be cropped in":
            "Размер кропа: уменьши, чтобы увидеть, как можно подрезать кадр",
        "Grids on the viewport: {}": "Сеток на вьюпорте: {}",
        "Pick a grid to draw it over the viewport": "Выбери сетку — она появится поверх вьюпорта",
        # title bar
        "Interface language": "Язык интерфейса",
        "Close": "Закрыть",
        "Switch to the light theme": "Светлая тема",
        "Switch to the dark theme": "Тёмная тема",
        "Expand panel": "Развернуть панель",
        "Collapse panel": "Свернуть панель",
        # camera
        "Camera": "Камера",
        "Look through a camera to get hints for it":
            "Посмотри через камеру, чтобы получить подсказки по ней",
        "left": "влево", "right": "вправо", "up": "вверх", "down": "вниз",
        "Horizon is level": "Горизонт ровный",
        "Horizon is tilted {:.1f}°: the camera leans to the {}":
            "Горизонт завален на {:.1f}°: камера наклонена {}",
        "Verticals are parallel": "Вертикали параллельны",
        "Verticals are corrected in the camera (it looks {:.1f}° {})":
            "Вертикали исправлены в камере (она смотрит на {:.1f}° {})",
        "Camera looks {:.1f}° {}: verticals converge":
            "Камера смотрит на {:.1f}° {}: вертикали сходятся",
        "Camera looks {:.0f}° {}: a chosen angle, verticals converge":
            "Камера смотрит на {:.0f}° {}: это выбранный ракурс, вертикали сходятся",
        "Very wide lens ({:.0f} mm): things near the edges stretch":
            "Очень широкий объектив ({:.0f} мм): у краёв всё растягивается",
        "Wide lens ({:.0f} mm): keep objects away from the edges":
            "Широкий объектив ({:.0f} мм): держи предметы подальше от краёв",
        "Lens {:.0f} mm": "Объектив {:.0f} мм",
        ", a low point of view": ", низкая точка съёмки",
        ", a high point of view": ", высокая точка съёмки",
        "Camera is {:.2f} m above the scene zero{}": "Камера на {:.2f} м выше нуля сцены{}",
        "Level": "Выровнять", "Correct": "Исправить", "Level camera": "Выровнять камеру",
        "level the horizon": "выровнять горизонт",
        "level the camera": "выровнять камеру",
        "correct the verticals": "исправить вертикали",
        "{} (Ctrl+Z takes it back)": "{} (Ctrl+Z вернёт как было)",
        "Nothing to fix here": "Здесь нечего исправлять",
        "Done: {}. Ctrl+Z takes it back": "Сделано: {}. Ctrl+Z вернёт как было",
        "Could not {}: {}": "Не удалось {}: {}",
        # selected objects
        "Selected objects": "Выделенные объекты",
        "further": "дальше", "closer": "ближе",
        "{} sits on a power point": "{} стоит в сильной точке",
        "sits on a line": "стоит на линии",
        "cannot reach the nearest line along the floor":
            "по полу до ближайшей линии не дойти",
        "to the nearest line: {}": "до ближайшей линии: {}",
        "cannot reach the nearest power point along the floor":
            "по полу до ближайшей сильной точки не дойти",
        "to the power point: {}": "до сильной точки: {}",
        "{} is behind the camera": "{} позади камеры",
        "To line": "К линии", "To point": "В точку",
        "Move it along the floor (Ctrl+Z takes it back)":
            "Передвинуть по полу (Ctrl+Z вернёт как было)",
        "Turn a grid on to see where things belong on it":
            "Включи сетку, чтобы увидеть, куда ставить предметы",
        "Make the camera view the active one to place objects":
            "Сделай вид из камеры активным, чтобы расставлять предметы",
        "This grid has no lines or points to put things on":
            "У этой сетки нет линий и точек для расстановки",
        "Select an object to see where it sits on the grid":
            "Выдели объект, чтобы увидеть, как он стоит на сетке",
        "Select up to {} objects": "Выдели не больше {} объектов",
        "Nothing to move here": "Здесь нечего двигать",
        "Moved {}. Ctrl+Z takes it back": "Передвинут {}. Ctrl+Z вернёт как было",
        "Could not move it: {}": "Не удалось передвинуть: {}",
        # whole frame
        "Whole frame": "Кадр целиком",
        "Check": "Проверить",
        "Look through the scene for objects the frame cuts or touches,\n"
        "and at how they weigh left against right":
            "Найти в сцене объекты, которые кадр режет или задевает,\n"
            "и оценить баланс левой и правой части",
        "Press Check to see what the frame cuts and how it is balanced":
            "Нажми «Проверить», чтобы увидеть, что режет край кадра и как он уравновешен",
        "the left edge": "левый край", "the top edge": "верхний край",
        "the right edge": "правый край", "the bottom edge": "нижний край",
        "{} barely shows at {}: take it out or bring it in":
            "{} едва виден ({}): убери из кадра или введи целиком",
        "{} is cut by {}, {:.0f}% of it is outside": "{}: режет {}, {:.0f}% за кадром",
        "{} touches {}: give it some air": "{} задевает {}: дай ему воздуха",
        "and {} more at the edges": "и ещё {} у краёв",
        "Nothing is cut by the edges of the frame or touches them":
            "Края кадра ничего не режут и не задевают",
        "The frame leans to the {}: {:.0f}% of what is in view sits there "
        "(by the boxes of the objects)":
            "Кадр перевешивает {}: там {:.0f}% того, что в кадре (по габаритам объектов)",
        "Left and right are in balance: {:.0f} / {:.0f}":
            "Лево и право уравновешены: {:.0f} / {:.0f}",
        "Select": "Выделить",
        "Select this object in the scene": "Выделить этот объект в сцене",
        "Make the camera view the active one to check the frame":
            "Сделай вид из камеры активным, чтобы проверить кадр",
        "No objects in view": "В кадре нет объектов",
        "Frame checked: {} objects in view": "Кадр проверен, объектов в кадре: {}",
        "Could not check the frame: {}": "Не удалось проверить кадр: {}",
        "That object is gone, check again": "Этого объекта уже нет, проверь заново",
        "Selected {}": "Выделен {}",
        "Could not select it: {}": "Не удалось выделить: {}",
        # render review
        "Render review": "Разбор рендера",
        "API key…": "API-ключ…",
        "Key": "Ключ",
        "Choose…": "Выбрать…",
        "Pick the rendered picture to review": "Выбрать отрендеренную картинку для разбора",
        "Review": "Разобрать",
        "Reviewing…": "Разбираю…",
        "Send this picture to the AI service for a review of its composition.\n"
        "It is billed to your API key; a review already made is shown again for free.":
            "Отправить картинку в ИИ-сервис на разбор композиции.\n"
            "Оплачивается с твоего API-ключа; готовый разбор показывается снова бесплатно.",
        "Language of the review": "Язык разбора",
        "Pins": "Метки",
        "Show the issues of the review as numbered pins over the viewport":
            "Показывать замечания разбора нумерованными метками на вьюпорте",
        "AI for render reviews": "ИИ для разбора рендеров",
        "Paste the key: the service is recognised by it. "
        "Leave the key empty to switch the reviews off.":
            "Вставь ключ — сервис определится по нему. "
            "Оставь ключ пустым, чтобы выключить разбор.",
        "API key": "API-ключ",
        "Service": "Сервис",
        "Model": "Модель",
        "Leave empty for the default: {}": "Пусто — модель по умолчанию: {}",
        "OK": "ОК",
        "Cancel": "Отмена",
        "API key saved": "API-ключ сохранён",
        "API key removed": "API-ключ удалён",
        "Render to review": "Рендер для разбора",
        "Enter an API key to switch render reviews on":
            "Введи API-ключ, чтобы включить разбор рендеров",
        "Change or remove the API key": "Изменить или удалить API-ключ",
        "No picture chosen": "Картинка не выбрана",
        "Optional: add an API key of Claude, ChatGPT, Gemini, Grok or OpenRouter and a "
        "finished render gets a deep review of its composition here. Everything above works "
        "without it.":
            "По желанию: добавь API-ключ Claude, ChatGPT, Gemini, Grok или OpenRouter, и "
            "готовый рендер получит здесь глубокий разбор композиции. Всё, что выше, "
            "работает и без него.",
        "Reviewing the picture, this can take a minute…":
            "Разбираю картинку, это может занять минуту…",
        "Choose a rendered picture to review": "Выбери отрендеренную картинку для разбора",
        "Press Review to send this picture": "Нажми «Разобрать», чтобы отправить картинку",
        "Picture sent for review": "Картинка отправлена на разбор",
        "Review ready: {}/10": "Разбор готов: {}/10",
        "Crop: ": "Кроп: ",
        "Review: the answer could not be read.": "Разбор: ответ не удалось прочитать.",
        "Review: the model declined to review this picture.":
            "Разбор: модель отказалась разбирать эту картинку.",
        "Review: the answer was cut off, try again.": "Разбор: ответ оборвался, попробуй ещё раз.",
        "Review: this file cannot be read as a picture (save the render as JPG or PNG).":
            "Разбор: файл не читается как картинка (сохрани рендер в JPG или PNG).",
        "Review: the picture could not be prepared.": "Разбор: не удалось подготовить картинку.",
        "Review: the API key was not accepted.": "Разбор: API-ключ не принят.",
        "Review: no credit left on this API key.": "Разбор: на этом API-ключе кончились средства.",
        "Review: the service blocked this picture ({}).":
            "Разбор: сервис заблокировал эту картинку ({}).",
        "Review: this API key may not use the model.":
            "Разбор: этому API-ключу модель недоступна.",
        "Review: the picture is too large to send.": "Разбор: картинка слишком большая.",
        "Review: too many requests or no credit left, try again later.":
            "Разбор: слишком много запросов или кончились средства, попробуй позже.",
        "Review: the service is overloaded, try again in a minute.":
            "Разбор: сервис перегружен, попробуй через минуту.",
        "Review: the service failed ({}), try again.": "Разбор: сбой сервиса ({}), попробуй ещё раз.",
        "Review: error {}. {}": "Разбор: ошибка {}. {}",
        "Review: no answer ({}).": "Разбор: нет ответа ({}).",
        "Review: the picture is not there any more.": "Разбор: картинки больше нет на месте.",
        "Review: no answer.": "Разбор: нет ответа.",
        # what a review is about, its part, keeping it
        "Composition": "Композиция",
        "Decor": "Декор",
        "Lighting": "Освещение",
        "Everything": "Всё сразу",
        "Materials and colour": "Материалы и цвет",
        "Realism": "Реализм",
        "What to look at and what to leave alone (optional)":
            "На что обратить внимание и что не трогать (необязательно)",
        "Your own wishes for the review, sent with the picture.\n"
        "A review asked for with other wishes is a review of its own.":
            "Ваши пожелания к разбору, уходят вместе с картинкой.\n"
            "Разбор с другими пожеланиями — отдельный разбор.",
        "Asked: {}": "Пожелания: {}",
        "What the review is about": "О чём разбор",
        "Picture…": "Картинка…",
        "Look at the picture. Drag a frame on it to review only that part.":
            "Посмотреть картинку. Обведите на ней рамку, чтобы разобрать только этот участок.",
        "Picture to review": "Картинка для разбора",
        "Drag a rectangle over the part to review. The whole picture is still sent, as context.":
            "Обведи рамкой участок для разбора. Вся картинка тоже отправляется — как контекст.",
        "Whole picture": "Вся картинка",
        "Click to show this issue on the viewport": "Нажми, чтобы показать это замечание на вьюпорте",
        "Save…": "Сохранить…",
        "Save this review as a text file, with the picture and its pins next to it":
            "Сохранить разбор текстовым файлом, рядом — картинка с метками",
        "Save the review": "Сохранить разбор",
        "Text (*.md *.txt)": "Текст (*.md *.txt)",
        "Reviewed: {}": "Разобрано: {}",
        ", a part of the picture": ", участок картинки",
        "Model: {}": "Модель: {}",
        "The review could not be saved ({}).": "Не удалось сохранить разбор ({}).",
        "Review saved: {}": "Разбор сохранён: {}",
        "Issues": "Замечания",
        "high": "важно", "medium": "средне", "low": "мелочь",
        "What works": "Что удалось",
        "Viewport": "Вьюпорт",
        "Show the viewport flipped left to right, with the grids.\n"
        "It is a picture for looking: the mouse still works in the real view.":
            "Показать вьюпорт отражённым слева направо, вместе с сетками.\n"
            "Это картинка для просмотра: мышь по-прежнему работает в настоящем виде.",
        "Render…": "Рендер…",
        "Show the rendered picture flipped left to right:\n"
        "the frame buffer of Corona or V-Ray, else the last render of 3ds Max":
            "Показать отрендеренную картинку отражённой слева направо:\n"
            "буфер кадра Corona или V-Ray, иначе последний рендер 3ds Max",
        "Gamma of the mirrored viewport and render: 3ds Max hands their\n"
        "pictures out without the display gamma. 2.2 matches the usual setting.":
            "Гамма отражённых вьюпорта и рендера: 3ds Max отдаёт их картинки\n"
            "без гаммы дисплея. 2.2 соответствует обычной настройке.",
        "The viewport is shown mirrored": "Вьюпорт показан зеркально",
        "The viewport is shown as it is": "Вьюпорт показан как есть",
        "Mirrored render": "Зеркало рендера",
        "Mirror": "Зеркало",
        "Flip the picture left to right, or show it as rendered":
            "Отразить картинку слева направо или показать как отрендерено",
        "Refresh": "Обновить",
        "Close": "Закрыть",
        "Nothing has been rendered yet ({}).": "Пока ничего не отрендерено ({}).",
        "Rendered picture: {}, {} x {}": "Отрендеренная картинка: {}, {} x {}",
        "Show or hide this block": "Показать или скрыть этот блок",
        "Flip": "Флип",
        "Move the camera to the other side of an axis: it looks at the\n"
        "same point from there at the same angle. One undo step.":
            "Перенести камеру на другую сторону оси: оттуда она смотрит\n"
            "на ту же точку под тем же углом. Отменяется одним шагом.",
        "Across the X axis: the camera crosses to the other side of it":
            "Через ось X: камера переходит на другую сторону от неё",
        "Across the Y axis: the camera crosses to the other side of it":
            "Через ось Y: камера переходит на другую сторону от неё",
        "Half way round the upright Z axis": "На пол-оборота вокруг вертикальной оси Z",
        "Camera pivot": "Пивот камеры",
        "Selected object": "Выбранный объект",
        "Where the axis goes through": "Через какую точку проходит ось",
        "This camera has no target to flip around":
            "У этой камеры нет цели, относительно которой перевернуть",
        "Select a camera or look through one to flip it":
            "Выберите камеру или смотрите через неё, чтобы перевернуть",
        "Select the object to flip the camera around":
            "Выберите объект, относительно которого перевернуть камеру",
        "{} flipped across {}. Ctrl+Z takes it back": "{}: флип по {}. Ctrl+Z отменяет",
        "Could not flip the camera: {}": "Не удалось перевернуть камеру: {}",
        "Text size": "Размер текста",
        "Panel": "Панель",
        "Review text": "Текст разбора",
    },
    "uk": {
        # grids
        "Rule of thirds": "Правило третин",
        "Golden ratio": "Золотий перетин",
        "Diagonals": "Діагоналі",
        "Golden triangle": "Золотий трикутник",
        "Golden spiral": "Золота спіраль",
        "Dynamic symmetry": "Динамічна симетрія",
        "Center cross": "Центральний хрест",
        "Custom grid": "Власна сітка",
        "Crop": "Кроп",
        "Two lines each way at 1/3 and 2/3": "По дві лінії на 1/3 і 2/3",
        "Two lines each way at 0.382 and 0.618": "По дві лінії на 0.382 і 0.618",
        "Corner to corner": "З кута в кут",
        "A diagonal with perpendiculars from the other two corners":
            "Діагональ і перпендикуляри до неї з двох інших кутів",
        "Spiral of the golden rectangle, kept in proportion inside the frame":
            "Спіраль золотого прямокутника, вписана в кадр без спотворень",
        "Both diagonals with their reciprocals": "Обидві діагоналі та перпендикуляри до них із кутів",
        "The middle of the frame": "Середина кадру",
        "Your own number of divisions": "Власна кількість поділок",
        "How the frame crops to another format": "Як кадр обріжеться під інший формат",
        "Grids": "Сітки",
        "All off": "Вимкнути всі",
        "Take every grid off the viewport": "Прибрати всі сітки з в'юпорта",
        "Opacity": "Прозорість",
        "Line": "Лінія",
        "Colour of the lines": "Колір ліній",
        "Flip": "Перевернути",
        "Centre": "По центру",
        "Put the crop back in the middle of the frame.\n"
        "To move it, drag its outline on the viewport.":
            "Повернути кроп у середину кадру.\n"
            "Щоб зсунути його, тягніть за рамку кропу на в'юпорті.",
        "Format the frame is cropped to": "Формат, під який обрізається кадр",
        "Lines across the width": "Ліній по ширині",
        "Lines across the height": "Ліній по висоті",
        "Size": "Розмір",
        "Size of the crop: make it smaller to see how the shot could be cropped in":
            "Розмір кропа: зменш, щоб побачити, як можна підрізати кадр",
        "Grids on the viewport: {}": "Сіток на в'юпорті: {}",
        "Pick a grid to draw it over the viewport": "Обери сітку — вона з'явиться поверх в'юпорта",
        # title bar
        "Interface language": "Мова інтерфейсу",
        "Close": "Закрити",
        "Switch to the light theme": "Світла тема",
        "Switch to the dark theme": "Темна тема",
        "Expand panel": "Розгорнути панель",
        "Collapse panel": "Згорнути панель",
        # camera
        "Camera": "Камера",
        "Look through a camera to get hints for it":
            "Подивись через камеру, щоб отримати підказки щодо неї",
        "left": "вліво", "right": "вправо", "up": "вгору", "down": "вниз",
        "Horizon is level": "Горизонт рівний",
        "Horizon is tilted {:.1f}°: the camera leans to the {}":
            "Горизонт завалений на {:.1f}°: камера нахилена {}",
        "Verticals are parallel": "Вертикалі паралельні",
        "Verticals are corrected in the camera (it looks {:.1f}° {})":
            "Вертикалі виправлені в камері (вона дивиться на {:.1f}° {})",
        "Camera looks {:.1f}° {}: verticals converge":
            "Камера дивиться на {:.1f}° {}: вертикалі сходяться",
        "Camera looks {:.0f}° {}: a chosen angle, verticals converge":
            "Камера дивиться на {:.0f}° {}: це обраний ракурс, вертикалі сходяться",
        "Very wide lens ({:.0f} mm): things near the edges stretch":
            "Дуже широкий об'єктив ({:.0f} мм): біля країв усе розтягується",
        "Wide lens ({:.0f} mm): keep objects away from the edges":
            "Широкий об'єктив ({:.0f} мм): тримай предмети далі від країв",
        "Lens {:.0f} mm": "Об'єктив {:.0f} мм",
        ", a low point of view": ", низька точка зйомки",
        ", a high point of view": ", висока точка зйомки",
        "Camera is {:.2f} m above the scene zero{}": "Камера на {:.2f} м вище нуля сцени{}",
        "Level": "Вирівняти", "Correct": "Виправити", "Level camera": "Вирівняти камеру",
        "level the horizon": "вирівняти горизонт",
        "level the camera": "вирівняти камеру",
        "correct the verticals": "виправити вертикалі",
        "{} (Ctrl+Z takes it back)": "{} (Ctrl+Z поверне як було)",
        "Nothing to fix here": "Тут нічого виправляти",
        "Done: {}. Ctrl+Z takes it back": "Зроблено: {}. Ctrl+Z поверне як було",
        "Could not {}: {}": "Не вдалося {}: {}",
        # selected objects
        "Selected objects": "Виділені об'єкти",
        "further": "далі", "closer": "ближче",
        "{} sits on a power point": "{} стоїть у сильній точці",
        "sits on a line": "стоїть на лінії",
        "cannot reach the nearest line along the floor":
            "по підлозі до найближчої лінії не дійти",
        "to the nearest line: {}": "до найближчої лінії: {}",
        "cannot reach the nearest power point along the floor":
            "по підлозі до найближчої сильної точки не дійти",
        "to the power point: {}": "до сильної точки: {}",
        "{} is behind the camera": "{} позаду камери",
        "To line": "До лінії", "To point": "У точку",
        "Move it along the floor (Ctrl+Z takes it back)":
            "Пересунути по підлозі (Ctrl+Z поверне як було)",
        "Turn a grid on to see where things belong on it":
            "Увімкни сітку, щоб побачити, куди ставити предмети",
        "Make the camera view the active one to place objects":
            "Зроби вид із камери активним, щоб розставляти предмети",
        "This grid has no lines or points to put things on":
            "У цієї сітки немає ліній і точок для розстановки",
        "Select an object to see where it sits on the grid":
            "Виділи об'єкт, щоб побачити, як він стоїть на сітці",
        "Select up to {} objects": "Виділи не більше {} об'єктів",
        "Nothing to move here": "Тут нічого пересувати",
        "Moved {}. Ctrl+Z takes it back": "Пересунуто {}. Ctrl+Z поверне як було",
        "Could not move it: {}": "Не вдалося пересунути: {}",
        # whole frame
        "Whole frame": "Кадр загалом",
        "Check": "Перевірити",
        "Look through the scene for objects the frame cuts or touches,\n"
        "and at how they weigh left against right":
            "Знайти у сцені об'єкти, які кадр ріже або зачіпає,\n"
            "і оцінити баланс лівої та правої частини",
        "Press Check to see what the frame cuts and how it is balanced":
            "Натисни «Перевірити», щоб побачити, що ріже край кадру і як він урівноважений",
        "the left edge": "лівий край", "the top edge": "верхній край",
        "the right edge": "правий край", "the bottom edge": "нижній край",
        "{} barely shows at {}: take it out or bring it in":
            "{} ледь видно ({}): прибери з кадру або введи повністю",
        "{} is cut by {}, {:.0f}% of it is outside": "{}: ріже {}, {:.0f}% за кадром",
        "{} touches {}: give it some air": "{} зачіпає {}: дай йому повітря",
        "and {} more at the edges": "і ще {} біля країв",
        "Nothing is cut by the edges of the frame or touches them":
            "Краї кадру нічого не ріжуть і не зачіпають",
        "The frame leans to the {}: {:.0f}% of what is in view sits there "
        "(by the boxes of the objects)":
            "Кадр переважує {}: там {:.0f}% того, що в кадрі (за габаритами об'єктів)",
        "Left and right are in balance: {:.0f} / {:.0f}":
            "Ліва і права частини врівноважені: {:.0f} / {:.0f}",
        "Select": "Виділити",
        "Select this object in the scene": "Виділити цей об'єкт у сцені",
        "Make the camera view the active one to check the frame":
            "Зроби вид із камери активним, щоб перевірити кадр",
        "No objects in view": "У кадрі немає об'єктів",
        "Frame checked: {} objects in view": "Кадр перевірено, об'єктів у кадрі: {}",
        "Could not check the frame: {}": "Не вдалося перевірити кадр: {}",
        "That object is gone, check again": "Цього об'єкта вже немає, перевір ще раз",
        "Selected {}": "Виділено {}",
        "Could not select it: {}": "Не вдалося виділити: {}",
        # render review
        "Render review": "Розбір рендера",
        "API key…": "API-ключ…",
        "Key": "Ключ",
        "Choose…": "Обрати…",
        "Pick the rendered picture to review": "Обрати відрендерену картинку для розбору",
        "Review": "Розібрати",
        "Reviewing…": "Розбираю…",
        "Send this picture to the AI service for a review of its composition.\n"
        "It is billed to your API key; a review already made is shown again for free.":
            "Надіслати картинку в ШІ-сервіс на розбір композиції.\n"
            "Оплачується з твого API-ключа; готовий розбір показується знову безкоштовно.",
        "Language of the review": "Мова розбору",
        "Pins": "Мітки",
        "Show the issues of the review as numbered pins over the viewport":
            "Показувати зауваження розбору нумерованими мітками на в'юпорті",
        "AI for render reviews": "ШІ для розбору рендерів",
        "Paste the key: the service is recognised by it. "
        "Leave the key empty to switch the reviews off.":
            "Встав ключ — сервіс визначиться за ним. "
            "Залиш ключ порожнім, щоб вимкнути розбір.",
        "API key": "API-ключ",
        "Service": "Сервіс",
        "Model": "Модель",
        "Leave empty for the default: {}": "Порожньо — типова модель: {}",
        "OK": "ОК",
        "Cancel": "Скасувати",
        "API key saved": "API-ключ збережено",
        "API key removed": "API-ключ видалено",
        "Render to review": "Рендер для розбору",
        "Enter an API key to switch render reviews on":
            "Введи API-ключ, щоб увімкнути розбір рендерів",
        "Change or remove the API key": "Змінити або видалити API-ключ",
        "No picture chosen": "Картинку не обрано",
        "Optional: add an API key of Claude, ChatGPT, Gemini, Grok or OpenRouter and a "
        "finished render gets a deep review of its composition here. Everything above works "
        "without it.":
            "За бажанням: додай API-ключ Claude, ChatGPT, Gemini, Grok або OpenRouter, і "
            "готовий рендер отримає тут глибокий розбір композиції. Усе, що вище, "
            "працює й без нього.",
        "Reviewing the picture, this can take a minute…":
            "Розбираю картинку, це може зайняти хвилину…",
        "Choose a rendered picture to review": "Обери відрендерену картинку для розбору",
        "Press Review to send this picture": "Натисни «Розібрати», щоб надіслати картинку",
        "Picture sent for review": "Картинку надіслано на розбір",
        "Review ready: {}/10": "Розбір готовий: {}/10",
        "Crop: ": "Кроп: ",
        "Review: the answer could not be read.": "Розбір: відповідь не вдалося прочитати.",
        "Review: the model declined to review this picture.":
            "Розбір: модель відмовилася розбирати цю картинку.",
        "Review: the answer was cut off, try again.": "Розбір: відповідь обірвалася, спробуй ще раз.",
        "Review: this file cannot be read as a picture (save the render as JPG or PNG).":
            "Розбір: файл не читається як картинка (збережи рендер у JPG або PNG).",
        "Review: the picture could not be prepared.": "Розбір: не вдалося підготувати картинку.",
        "Review: the API key was not accepted.": "Розбір: API-ключ не прийнято.",
        "Review: no credit left on this API key.": "Розбір: на цьому API-ключі скінчилися кошти.",
        "Review: the service blocked this picture ({}).":
            "Розбір: сервіс заблокував цю картинку ({}).",
        "Review: this API key may not use the model.":
            "Розбір: цьому API-ключу модель недоступна.",
        "Review: the picture is too large to send.": "Розбір: картинка завелика.",
        "Review: too many requests or no credit left, try again later.":
            "Розбір: забагато запитів або скінчилися кошти, спробуй пізніше.",
        "Review: the service is overloaded, try again in a minute.":
            "Розбір: сервіс перевантажений, спробуй за хвилину.",
        "Review: the service failed ({}), try again.": "Розбір: збій сервісу ({}), спробуй ще раз.",
        "Review: error {}. {}": "Розбір: помилка {}. {}",
        "Review: no answer ({}).": "Розбір: немає відповіді ({}).",
        "Review: the picture is not there any more.": "Розбір: картинки вже немає на місці.",
        "Review: no answer.": "Розбір: немає відповіді.",
        # what a review is about, its part, keeping it
        "Composition": "Композиція",
        "Decor": "Декор",
        "Lighting": "Освітлення",
        "Everything": "Усе одразу",
        "Materials and colour": "Матеріали й колір",
        "Realism": "Реалізм",
        "What to look at and what to leave alone (optional)":
            "На що звернути увагу і чого не чіпати (необов'язково)",
        "Your own wishes for the review, sent with the picture.\n"
        "A review asked for with other wishes is a review of its own.":
            "Ваші побажання до розбору, надсилаються разом із картинкою.\n"
            "Розбір з іншими побажаннями — окремий розбір.",
        "Asked: {}": "Побажання: {}",
        "What the review is about": "Про що розбір",
        "Picture…": "Картинка…",
        "Look at the picture. Drag a frame on it to review only that part.":
            "Подивитися картинку. Обведіть на ній рамку, щоб розібрати лише цю ділянку.",
        "Picture to review": "Картинка для розбору",
        "Drag a rectangle over the part to review. The whole picture is still sent, as context.":
            "Обведи рамкою ділянку для розбору. Уся картинка теж надсилається — як контекст.",
        "Whole picture": "Уся картинка",
        "Click to show this issue on the viewport": "Натисни, щоб показати це зауваження на в'юпорті",
        "Save…": "Зберегти…",
        "Save this review as a text file, with the picture and its pins next to it":
            "Зберегти розбір текстовим файлом, поруч — картинка з мітками",
        "Save the review": "Зберегти розбір",
        "Text (*.md *.txt)": "Текст (*.md *.txt)",
        "Reviewed: {}": "Розібрано: {}",
        ", a part of the picture": ", ділянка картинки",
        "Model: {}": "Модель: {}",
        "The review could not be saved ({}).": "Не вдалося зберегти розбір ({}).",
        "Review saved: {}": "Розбір збережено: {}",
        "Issues": "Зауваження",
        "high": "важливо", "medium": "середнє", "low": "дрібниця",
        "What works": "Що вдалося",
        "Viewport": "В'юпорт",
        "Show the viewport flipped left to right, with the grids.\n"
        "It is a picture for looking: the mouse still works in the real view.":
            "Показати в'юпорт відбитим зліва направо, разом із сітками.\n"
            "Це картинка для перегляду: миша й далі працює у справжньому виді.",
        "Render…": "Рендер…",
        "Show the rendered picture flipped left to right:\n"
        "the frame buffer of Corona or V-Ray, else the last render of 3ds Max":
            "Показати відрендерену картинку відбитою зліва направо:\n"
            "буфер кадру Corona або V-Ray, інакше останній рендер 3ds Max",
        "Gamma of the mirrored viewport and render: 3ds Max hands their\n"
        "pictures out without the display gamma. 2.2 matches the usual setting.":
            "Гама відбитих в'юпорта й рендера: 3ds Max віддає їхні картинки\n"
            "без гами дисплея. 2.2 відповідає звичайному налаштуванню.",
        "The viewport is shown mirrored": "В'юпорт показано дзеркально",
        "The viewport is shown as it is": "В'юпорт показано як є",
        "Mirrored render": "Дзеркало рендера",
        "Mirror": "Дзеркало",
        "Flip the picture left to right, or show it as rendered":
            "Відбити картинку зліва направо або показати як відрендерено",
        "Refresh": "Оновити",
        "Close": "Закрити",
        "Nothing has been rendered yet ({}).": "Поки нічого не відрендерено ({}).",
        "Rendered picture: {}, {} x {}": "Відрендерена картинка: {}, {} x {}",
        "Show or hide this block": "Показати або сховати цей блок",
        "Flip": "Фліп",
        "Move the camera to the other side of an axis: it looks at the\n"
        "same point from there at the same angle. One undo step.":
            "Перенести камеру на інший бік осі: звідти вона дивиться\n"
            "на ту саму точку під тим самим кутом. Скасовується одним кроком.",
        "Across the X axis: the camera crosses to the other side of it":
            "Через вісь X: камера переходить на інший бік від неї",
        "Across the Y axis: the camera crosses to the other side of it":
            "Через вісь Y: камера переходить на інший бік від неї",
        "Half way round the upright Z axis": "На пів оберту навколо вертикальної осі Z",
        "Camera pivot": "Півот камери",
        "Selected object": "Вибраний об'єкт",
        "Where the axis goes through": "Через яку точку проходить вісь",
        "This camera has no target to flip around":
            "У цієї камери немає цілі, відносно якої перевернути",
        "Select a camera or look through one to flip it":
            "Виберіть камеру або дивіться через неї, щоб перевернути",
        "Select the object to flip the camera around":
            "Виберіть об'єкт, відносно якого перевернути камеру",
        "{} flipped across {}. Ctrl+Z takes it back": "{}: фліп по {}. Ctrl+Z скасовує",
        "Could not flip the camera: {}": "Не вдалося перевернути камеру: {}",
        "Text size": "Розмір тексту",
        "Panel": "Панель",
        "Review text": "Текст розбору",
    },
}


def tr(text):
    """The text in the language of the panel (English when there is none)."""
    return TR.get(LANG, {}).get(text, text)


# ---------------------------------------------------------------------------
# Grid geometry. Everything is in frame units: (0, 0) is the top left corner
# of the render frame, (1, 1) the bottom right; aspect = frame width / height.
# A shape is (points, closed, dim): dim ones are construction lines.
# ---------------------------------------------------------------------------
def inscribed(aspect, ratio):
    """Largest centred rectangle of the width / height `ratio` inside a frame
    of the given aspect: (x, y, w, h) in frame units."""
    if aspect <= 0 or ratio <= 0:
        return (0.0, 0.0, 1.0, 1.0)
    if aspect > ratio:
        w, h = ratio / aspect, 1.0
    else:
        w, h = 1.0, aspect / ratio
    return ((1.0 - w) / 2.0, (1.0 - h) / 2.0, w, h)


def tidy_shift(shift):
    """Where the crop sits in the room the frame leaves it, across and down:
    -1 at the left / top edge, 0 in the middle, 1 at the right / bottom."""
    try:
        sx, sy = [min(1.0, max(-1.0, float(value))) for value in shift]
    except (TypeError, ValueError):
        return (0.0, 0.0)
    return (round(sx, 4), round(sy, 4))


def crop_rect(aspect, ratio, scale=1.0, shift=(0.0, 0.0)):
    """The crop: the largest rectangle of that ratio in the frame, made
    smaller by `scale` (1 = as large as it gets) and moved off the middle of
    the frame by `shift` (see tidy_shift): (x, y, w, h) in frame units."""
    _x, _y, w, h = inscribed(aspect, ratio)
    scale = min(1.0, max(0.05, float(scale)))
    w, h = w * scale, h * scale
    sx, sy = tidy_shift(shift)
    return ((1.0 - w) / 2.0 * (1.0 + sx), (1.0 - h) / 2.0 * (1.0 + sy), w, h)


def _lines(xs, ys):
    shapes = [([(x, 0.0), (x, 1.0)], False, False) for x in xs]
    shapes += [([(0.0, y), (1.0, y)], False, False) for y in ys]
    return shapes


def _flip(points, variant):
    """Variant bit 1 mirrors left-right, bit 2 top-bottom."""
    return [((1.0 - x) if variant & 1 else x, (1.0 - y) if variant & 2 else y)
            for x, y in points]


def triangle_shapes(aspect, variant):
    """The diagonal from the bottom left to the top right corner and the
    perpendiculars dropped on it from the other two corners."""
    a2 = aspect * aspect
    t1 = 1.0 / (a2 + 1.0)                   # foot of the one from the top left
    t2 = a2 / (a2 + 1.0)                    # ... from the bottom right
    lines = [[(0.0, 1.0), (1.0, 0.0)],
             [(0.0, 0.0), (t1, 1.0 - t1)],
             [(1.0, 1.0), (t2, 1.0 - t2)]]
    return [(_flip(points, variant & 1), False, False) for points in lines]


def dynamic_shapes(aspect):
    """Both diagonals and the four reciprocals: from every corner, the line
    perpendicular to the diagonal it is not on, up to the edge of the frame."""
    t = min(aspect, 1.0 / aspect)
    end = (t / aspect, aspect * t)          # of the one from the top left
    shapes = [([(0.0, 1.0), (1.0, 0.0)], False, False),
              ([(0.0, 0.0), (1.0, 1.0)], False, False)]
    for variant in range(4):
        shapes.append((_flip([(0.0, 0.0), end], variant), False, True))
    return shapes


def spiral_shapes(aspect, variant, turns=10, steps=12):
    """Golden spiral with its squares, inside the largest golden rectangle
    that fits the frame (lying for a landscape frame, standing for a portrait
    one), so the spiral is never stretched."""
    landscape = aspect >= 1.0
    bx, by, bw, bh = inscribed(aspect, PHI if landscape else 1.0 / PHI)

    def place(px, py):
        u, v = px / PHI, py
        if variant & 1:
            u = 1.0 - u
        if variant & 2:
            v = 1.0 - v
        if not landscape:
            u, v = v, u
        return (bx + u * bw, by + v * bh)

    # A golden rectangle PHI x 1: cut a square off the left, the top, the
    # right, the bottom of what is left, and so on; each square holds a
    # quarter of a circle.
    x, y, w, h = 0.0, 0.0, PHI, 1.0
    curve, squares = [], []
    for i in range(turns):
        side = i % 4
        if side == 0:
            s = h
            corner, centre = (x, y), (x + s, y + s)
            x += s
            w -= s
        elif side == 1:
            s = w
            corner, centre = (x, y), (x, y + s)
            y += s
            h -= s
        elif side == 2:
            s = h
            corner, centre = (x + w - s, y), (x + w - s, y)
            w -= s
        else:
            s = w
            corner, centre = (x, y + h - s), (x + s, y + h - s)
            h -= s
        squares.append([place(corner[0], corner[1]), place(corner[0] + s, corner[1]),
                        place(corner[0] + s, corner[1] + s), place(corner[0], corner[1] + s)])
        start = 180.0 + 90.0 * side
        for k in range(steps + 1):
            if k == 0 and curve:
                continue                    # the arcs share their end points
            angle = math.radians(start + 90.0 * k / steps)
            curve.append(place(centre[0] + s * math.cos(angle),
                               centre[1] + s * math.sin(angle)))
    shapes = [(square, True, True) for square in squares]
    shapes.append((curve, False, False))
    return shapes


def grid_shapes(key, aspect, variant=0, divs=(4, 4), crop=1.0, crop_scale=1.0,
                crop_shift=(0.0, 0.0)):
    """Shapes of one grid for a frame of the given aspect."""
    if aspect <= 0:
        return []
    if key == "thirds":
        return _lines((1.0 / 3.0, 2.0 / 3.0), (1.0 / 3.0, 2.0 / 3.0))
    if key == "phi":
        return _lines((1.0 - 1.0 / PHI, 1.0 / PHI), (1.0 - 1.0 / PHI, 1.0 / PHI))
    if key == "diagonals":
        return [([(0.0, 0.0), (1.0, 1.0)], False, False),
                ([(0.0, 1.0), (1.0, 0.0)], False, False)]
    if key == "triangle":
        return triangle_shapes(aspect, variant)
    if key == "spiral":
        return spiral_shapes(aspect, variant)
    if key == "dynamic":
        return dynamic_shapes(aspect)
    if key == "cross":
        return _lines((0.5,), (0.5,))
    if key == "custom":
        nx, ny = max(0, int(divs[0])), max(0, int(divs[1]))
        return _lines([float(i) / (nx + 1) for i in range(1, nx + 1)],
                      [float(i) / (ny + 1) for i in range(1, ny + 1)])
    if key == "crop":
        x, y, w, h = crop_rect(aspect, crop, crop_scale, crop_shift)
        return [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True, False)]
    return []


# ---------------------------------------------------------------------------
# Camera hints. The maths works on plain tuples, so it is checked without a
# scene; read_camera() further down fills `info` from a camera node.
# ---------------------------------------------------------------------------
def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(v):
    length = math.sqrt(_dot(v, v))
    return None if length < 1e-9 else (v[0] / length, v[1] / length, v[2] / length)


def level_axes(direction):
    """(right, up) of a camera that looks along `direction` with a level
    horizon, or None when it looks straight up or down."""
    d = _unit(direction)
    right = _unit(_cross(d, (0.0, 0.0, 1.0))) if d else None
    if right is None:
        return None
    return right, _cross(right, d)


def camera_angles(right, direction):
    """(pitch, roll) in degrees from the camera's right axis and the way it
    looks: pitch above (+) or below (-) the horizontal, roll around the view
    axis (+ when the right side of the camera is the higher one)."""
    d = _unit(direction)
    r = _unit(right)
    if d is None or r is None:
        return 0.0, 0.0
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, d[2]))))
    axes = level_axes(d)
    if axes is None:
        return pitch, 0.0
    return pitch, math.degrees(math.atan2(_dot(r, axes[1]), _dot(r, axes[0])))


def focal_length(fov):
    """Focal length in mm on 36 mm film for a horizontal field of view."""
    half = math.radians(min(179.0, max(1.0, fov))) / 2.0
    return 18.0 / math.tan(half)


def camera_hints(info):
    """What to say about a camera: [{key, level, text, fixes}], level is
    "ok", "warn" or "info", fixes are (button text, action of fix_camera)."""
    hints = []

    def add(key, level, text, fixes=()):
        hints.append({"key": key, "level": level, "text": text, "fixes": list(fixes)})

    roll = info["roll"]
    if abs(roll) < LEVEL_EPS:
        add("roll", "ok", tr("Horizon is level"))
    else:
        add("roll", "warn", tr("Horizon is tilted {:.1f}°: the camera leans to the {}").format(
            abs(roll), tr("left") if roll > 0 else tr("right")), [("Level", "level_roll")])

    pitch = info["pitch"]
    way = tr("up") if pitch > 0 else tr("down")
    if abs(pitch) < LEVEL_EPS:
        add("verticals", "ok", tr("Verticals are parallel"))
    elif info["corrected"]:
        add("verticals", "ok",
            tr("Verticals are corrected in the camera (it looks {:.1f}° {})")
            .format(abs(pitch), way))
    elif abs(pitch) <= DELIBERATE_PITCH:
        fixes = [("Correct", "auto_tilt")] if info["can_correct"] else []
        fixes.append(("Level camera", "level_pitch"))
        add("verticals", "warn", tr("Camera looks {:.1f}° {}: verticals converge").format(
            abs(pitch), way), fixes)
    else:
        add("verticals", "info",
            tr("Camera looks {:.0f}° {}: a chosen angle, verticals converge")
            .format(abs(pitch), way))

    focal = focal_length(info["fov"])
    if focal < 18.0:
        add("lens", "warn", tr("Very wide lens ({:.0f} mm): things near the edges stretch")
            .format(focal))
    elif focal < 24.0:
        add("lens", "info", tr("Wide lens ({:.0f} mm): keep objects away from the edges")
            .format(focal))
    else:
        add("lens", "ok", tr("Lens {:.0f} mm").format(focal))

    height = info.get("height_m")
    if height is not None:
        if height < 0.6:
            note = tr(", a low point of view")
        elif height > 1.8:
            note = tr(", a high point of view")
        else:
            note = ""
        add("height", "info",
            tr("Camera is {:.2f} m above the scene zero{}").format(height, note))
    return hints


# ---------------------------------------------------------------------------
# Object hints: where a thing sits in the frame and how to move it along the
# floor so that it lands on a line or a power point of a grid.
#
# A `view` is {"rows": the four rows of the viewport's world-to-view matrix,
# "tan": tan(horizontal fov / 2), "aspect": frame width / height}. The matrix
# is the viewport's own (viewport.getTM), not the camera node's: a tilt or
# shift of the camera lives in it as a shear, and a projection worked out
# from the node alone is off by tens of pixels then (probed with CoronaCam).
# ---------------------------------------------------------------------------
def project(view, p):
    """World point -> (u, v, depth) in frame units; None behind the camera."""
    r1, r2, r3, t = view["rows"]
    x = p[0] * r1[0] + p[1] * r2[0] + p[2] * r3[0] + t[0]
    y = p[0] * r1[1] + p[1] * r2[1] + p[2] * r3[1] + t[1]
    depth = -(p[0] * r1[2] + p[1] * r2[2] + p[2] * r3[2] + t[2])
    if depth <= 1e-9:
        return None
    a = view["tan"]
    b = a / view["aspect"]
    return (0.5 + x / (depth * a) / 2.0, 0.5 - y / (depth * b) / 2.0, depth)


def unproject_to_height(view, u, v, height):
    """World point of the given height (Z) seen at (u, v) of the frame, or
    None when the view never meets that height there."""
    r1, r2, r3, t = view["rows"]
    cx = view["tan"] * (2.0 * u - 1.0)
    cy = view["tan"] / view["aspect"] * (1.0 - 2.0 * v)
    # x + z * cx = 0 and y + z * cy = 0 in view space: two lines in X, Y.
    a11, a12 = r1[0] + cx * r1[2], r2[0] + cx * r2[2]
    a21, a22 = r1[1] + cy * r1[2], r2[1] + cy * r2[2]
    b1 = -(height * (r3[0] + cx * r3[2]) + t[0] + cx * t[2])
    b2 = -(height * (r3[1] + cy * r3[2]) + t[1] + cy * t[2])
    det = a11 * a22 - a12 * a21
    if abs(det) < 1e-12:
        return None
    point = ((b1 * a22 - a12 * b2) / det, (a11 * b2 - b1 * a21) / det, height)
    return point if project(view, point) is not None else None


def floor_axes(view):
    """(right, forward): unit directions along the floor that move a thing
    to the right of the frame and away from the camera."""
    r1, r2, r3, _t = view["rows"]
    right = _unit((r1[0], r2[0], 0.0))
    forward = _unit((-r1[2], -r2[2], 0.0))
    return right, forward


def frame_box(view, corners):
    """(u0, v0, u1, v1) of world points in the frame, None when one of them
    is behind the camera."""
    us, vs = [], []
    for corner in corners:
        point = project(view, corner)
        if point is None:
            return None
        us.append(point[0])
        vs.append(point[1])
    return (min(us), min(vs), max(us), max(vs))


def box_centre(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def solve_move(view, corners, anchor, target, sideways=None, steps=12):
    """How to move a thing along the floor so that the middle of what it
    covers in the frame comes to `target` (u, v): (dx, dy, 0), or None when
    it cannot get there. With `sideways` (a unit direction) it only slides
    along that, and only the u of the target counts."""
    delta = (0.0, 0.0, 0.0)
    for _ in range(steps):
        moved = [(c[0] + delta[0], c[1] + delta[1], c[2]) for c in corners]
        box = frame_box(view, moved)
        if box is None:
            return None
        centre = box_centre(box)
        du = target[0] - centre[0]
        dv = 0.0 if sideways else target[1] - centre[1]
        if abs(du) < 1e-6 and abs(dv) < 1e-6:
            break
        at = (anchor[0] + delta[0], anchor[1] + delta[1], anchor[2])
        seen = project(view, at)
        if seen is None:
            return None
        there = unproject_to_height(view, seen[0] + du, seen[1] + dv, at[2])
        if there is None:
            return None
        step = (there[0] - at[0], there[1] - at[1], 0.0)
        if sideways:
            along = _dot(step, sideways)
            step = (sideways[0] * along, sideways[1] * along, 0.0)
        delta = (delta[0] + step[0], delta[1] + step[1], 0.0)
    return delta


def grid_targets(key, aspect, variant=0, divs=(4, 4)):
    """What a grid offers to put things on: (x of its vertical lines, its
    power points), in frame units."""
    def crossings(xs, ys):
        return list(xs), [(x, y) for x in xs for y in ys]

    if aspect <= 0:
        return [], []
    if key == "thirds":
        return crossings((1.0 / 3.0, 2.0 / 3.0), (1.0 / 3.0, 2.0 / 3.0))
    if key == "phi":
        return crossings((1.0 - 1.0 / PHI, 1.0 / PHI), (1.0 - 1.0 / PHI, 1.0 / PHI))
    if key == "cross":
        return crossings((0.5,), (0.5,))
    if key == "custom":
        nx, ny = max(0, int(divs[0])), max(0, int(divs[1]))
        return crossings([float(i) / (nx + 1) for i in range(1, nx + 1)],
                         [float(i) / (ny + 1) for i in range(1, ny + 1)])
    if key == "diagonals":
        return [], [(0.5, 0.5)]
    if key == "triangle":                   # where the perpendiculars meet the diagonal
        return [], [shape[0][1] for shape in triangle_shapes(aspect, variant)[1:]]
    if key == "spiral":                     # the eye of the spiral
        return [], [spiral_shapes(aspect, variant)[-1][0][-1]]
    if key == "dynamic":                    # the centre and the feet of the reciprocals
        feet = [shape[0][1] for shape in triangle_shapes(aspect, 0)[1:]]
        feet += [shape[0][1] for shape in triangle_shapes(aspect, 1)[1:]]
        return [], [(0.5, 0.5)] + feet
    return [], []


def placement(view, corners, anchor, lines, points):
    """Where a thing sits and how to bring it to the nearest line and the
    nearest power point: {"centre", "line": (x, move) or None, "point":
    ((u, v), move) or None}; a move is (dx, dy, 0), None when unreachable,
    and (0, 0, 0) when it is there already. None when it is not in view."""
    box = frame_box(view, corners)
    if box is None:
        return None
    centre = box_centre(box)
    aspect = view["aspect"]
    result = {"centre": centre, "line": None, "point": None}
    if lines:
        x = min(lines, key=lambda value: abs(value - centre[0]))
        if abs(x - centre[0]) < ON_LINE:
            move = (0.0, 0.0, 0.0)
        else:
            move = solve_move(view, corners, anchor, (x, centre[1]),
                              sideways=floor_axes(view)[0])
        result["line"] = (x, move)
    if points:
        def apart(point):                   # as seen: the frame is wider than it is high
            return math.hypot((point[0] - centre[0]) * aspect, point[1] - centre[1])
        point = min(points, key=apart)
        if apart(point) < ON_LINE * 1.5:
            move = (0.0, 0.0, 0.0)
        else:
            move = solve_move(view, corners, anchor, point)
        result["point"] = (point, move)
    return result


def describe_move(view, move, fmt):
    """A move along the floor in words: '12cm right, 30cm closer'; fmt turns
    a length into text."""
    right, forward = floor_axes(view)
    parts = []
    for axis, plus, minus in ((right, tr("right"), tr("left")),
                              (forward, tr("further"), tr("closer"))):
        if axis is None:
            continue
        amount = _dot(move, axis)
        if abs(amount) > 1e-4 * max(1.0, math.sqrt(_dot(move, move))):
            parts.append("{} {}".format(fmt(abs(amount)), plus if amount > 0 else minus))
    return ", ".join(parts)


def is_still(move):
    return move is not None and abs(move[0]) < 1e-9 and abs(move[1]) < 1e-9


def object_hint(index, name, view, place, fmt):
    """The hint of one selected object from its placement()."""
    line, point = place["line"], place["point"]
    on_line = line is not None and is_still(line[1])
    on_point = point is not None and is_still(point[1])
    parts, fixes = [], []
    if on_point:
        return {"key": "object{}".format(index), "level": "ok", "fixes": [],
                "text": tr("{} sits on a power point").format(name)}
    if on_line:
        parts.append(tr("sits on a line"))
    elif line is not None:
        if line[1] is None:
            parts.append(tr("cannot reach the nearest line along the floor"))
        else:
            parts.append(tr("to the nearest line: {}").format(
                describe_move(view, line[1], fmt)))
            fixes.append(("To line", ("move", index, "line")))
    if point is not None:
        if point[1] is None:
            parts.append(tr("cannot reach the nearest power point along the floor"))
        else:
            parts.append(tr("to the power point: {}").format(
                describe_move(view, point[1], fmt)))
            fixes.append(("To point", ("move", index, "point")))
    return {"key": "object{}".format(index), "fixes": fixes,
            "level": "ok" if on_line else ("warn" if fixes else "info"),
            "text": "{}: {}".format(name, "; ".join(parts))}


# ---------------------------------------------------------------------------
# The frame as a whole: what its edges cut or touch, and how the things in
# it weigh left against right. Works on the boxes the objects cover in the
# frame, so it is a quick look, not a judgement: boxes overlap and hide
# each other, and a box is larger than the thing in it.
# ---------------------------------------------------------------------------
EDGES = ("the left edge", "the top edge", "the right edge", "the bottom edge")
BACKDROP_SPAN = 0.6                         # wider or higher than this: walls, floor, ceiling
TOUCH = 0.008                               # this close to an edge reads as touching it
LEAN = 0.68                                 # this share of the weight on one side is a lean


def frame_check(items, limit=6):
    """Hints for [(name, (u0, v0, u1, v1))], the boxes of the visible
    objects in frame units. Returns (hints, index of the object of each
    hint that has a "Select" button, in the order of the hints)."""
    found = []                              # (area in view, index, text)
    left = right = 0.0
    in_view = 0
    for index, (name, box) in enumerate(items):
        u0, v0, u1, v1 = box
        area = (u1 - u0) * (v1 - v0)
        cu0, cv0, cu1, cv1 = max(u0, 0.0), max(v0, 0.0), min(u1, 1.0), min(v1, 1.0)
        if area <= 1e-9 or cu1 <= cu0 or cv1 <= cv0:
            continue                        # not in the frame
        if cu1 - cu0 > BACKDROP_SPAN or cv1 - cv0 > BACKDROP_SPAN:
            continue                        # the room itself is always cut
        seen = (cu1 - cu0) * (cv1 - cv0)
        in_view += 1
        middle = min(max(0.5, cu0), cu1)
        left += (middle - cu0) * (cv1 - cv0)
        right += (cu1 - middle) * (cv1 - cv0)
        share = seen / area
        if share < 0.02:
            continue
        if share < 0.98:
            over = (-u0, -v0, u1 - 1.0, v1 - 1.0)
            edge = tr(EDGES[max(range(4), key=lambda i: over[i])])
            if share < 0.5:
                text = tr("{} barely shows at {}: take it out or bring it in").format(
                    name, edge)
            else:
                text = tr("{} is cut by {}, {:.0f}% of it is outside").format(
                    name, edge, (1.0 - share) * 100.0)
        else:
            gaps = (u0, v0, 1.0 - u1, 1.0 - v1)
            nearest = min(range(4), key=lambda i: gaps[i])
            if gaps[nearest] >= TOUCH:
                continue
            text = tr("{} touches {}: give it some air").format(name, tr(EDGES[nearest]))
        found.append((seen, index, text))
    if not in_view:
        return [], []                       # nothing but the room: nothing to say
    found.sort(key=lambda item: -item[0])
    hints, picks = [], []
    for _seen, index, text in found[:limit]:
        hints.append({"key": "edge{}".format(len(picks)), "level": "warn", "text": text,
                      "fixes": [("Select", ("select", len(picks)))]})
        picks.append(index)
    if len(found) > limit:
        hints.append({"key": "more", "level": "info", "fixes": [],
                      "text": tr("and {} more at the edges").format(len(found) - limit)})
    if not found:
        hints.append({"key": "edges", "level": "ok", "fixes": [],
                      "text": tr("Nothing is cut by the edges of the frame or touches them")})
    total = left + right
    if total > 0.01:
        share = left / total
        if share >= LEAN or share <= 1.0 - LEAN:
            hints.append({"key": "balance", "level": "warn", "fixes": [],
                          "text": tr("The frame leans to the {}: {:.0f}% of what is in view sits "
                                     "there (by the boxes of the objects)").format(
                                         tr("left") if share >= LEAN else tr("right"),
                                         max(share, 1.0 - share) * 100.0)})
        else:
            hints.append({"key": "balance", "level": "ok", "fixes": [],
                          "text": tr("Left and right are in balance: {:.0f} / {:.0f}").format(
                              share * 100.0, (1.0 - share) * 100.0)})
    return hints, picks


# ---------------------------------------------------------------------------
# Render review: what is asked of the model and how its answer is read.
# ---------------------------------------------------------------------------
class ReviewError(RuntimeError):
    """Anything that kept a review from arriving; the text goes to the status line."""


REVIEW_SYSTEM = """You are an art director reviewing {subject} of a finished 3D render \
(interior, architectural or product visualisation) for the 3D artist who made it. The artist \
still has the scene open and can move the camera, change the lens, move or swap decor and \
change the lights, so your advice is acted on directly in 3D.

{judge}

Be specific enough to act on: name the object, say which way to move it or the camera and \
roughly how far (as a share of the frame, or in plain words such as "half its own width"). \
Give each issue the point of the frame it is about, x and y from 0 to 1 with the origin at \
the top left corner. List at most {max_issues} issues, the one that would improve the picture \
most first. Name real strengths too, so that the artist knows what to keep. If the picture \
is already good, say so and keep the list short rather than inventing problems.

The score is from 1 to 10 for {subject} alone: 5 is competent but unremarkable, 8 and above \
is portfolio quality.

Write every text in {language}."""

# What a review can be about: key, name in the panel, the words for it in the
# instructions, and what the model is told to judge.
FOCUSES = (
    ("all", "Everything", "the overall quality",
     "Judge the picture as a whole, the way a client or an art director sees it: composition "
     "and framing, lighting and mood, decor and styling, materials and colour, and how "
     "believable it looks. Do not go through these one by one: pick what holds this very "
     "picture back the most, whatever side of it that is, and say in each issue what to do "
     "about it in the scene."),
    ("composition", "Composition", "the composition",
     "Judge the composition, not the rendering: framing and crop, where the main subject and "
     "the decor sit against the compositional lines (thirds, golden ratio, diagonals), balance "
     "of visual weight, leading lines, horizon and verticals, layers of depth, empty space, "
     "what the edges of the frame cut or touch, and how light and contrast pull the eye. Leave "
     "noise, materials and render settings alone unless they change where the eye goes."),
    ("decor", "Decor", "the decor and styling",
     "Judge the decor and styling, not the camera: whether what stands in the shot suits the "
     "room and the main subject, how much of it there is (bare or cluttered), how it is "
     "grouped, its scale against the furniture, the variety of heights, its colours and "
     "materials against the palette of the scene, whether it supports the main subject or "
     "fights it, and what looks staged, repeated or out of place. Say what to remove, move or "
     "swap, and what to add and where: name the kind of object, its size, colour and "
     "material."),
    ("lighting", "Lighting", "the lighting",
     "Judge the lighting, not the framing: the direction and softness of the main light, the "
     "balance of daylight and lamps, exposure, blown highlights and blocked shadows, contrast, "
     "colour temperature and colour casts where lights mix, how the light shapes the main "
     "subject and parts it from the background, reflections and highlights on the materials, "
     "and the mood. Advise what can be done in the scene: move, turn or resize a light, change "
     "its intensity or temperature, add a fill or an accent, turn the sun or the environment "
     "map, change the exposure or the white balance of the camera."),
    ("materials", "Materials and colour", "the materials and colours",
     "Judge the materials and the colours, not the framing: whether each surface reads as "
     "what it is meant to be (wood, stone, fabric, metal, glass), the scale and repetition of "
     "textures, reflections and roughness, relief, surfaces that are too clean or too "
     "uniform, and the palette of the shot: how many colours, how saturated, warm against "
     "cold, where the accents are and whether the colours support the main subject. Advise "
     "what to change in the scene: which material and how (scale of the texture, roughness, "
     "colour, variation), or which object to recolour or swap."),
    ("realism", "Realism", "the realism",
     "Judge how believable the picture is as a photograph of a real place, and what gives it "
     "away as computer-made: scale and proportions of objects, objects that float or cut into "
     "each other, missing contact shadows, surfaces too clean, straight or uniform, repeated "
     "objects and textures, edges without bevels, missing signs of life and use, light with "
     "no visible source, flat or overdone exposure, and lens effects a real camera would or "
     "would not give. Advise what to change in the scene so that it reads as a photograph."),
)
FOCUS_KEYS = tuple(f[0] for f in FOCUSES)


def focus_info(focus):
    """(key, name, subject, what to judge) of a kind of review; the review of
    everything for one that is not known."""
    for info in FOCUSES:
        if info[0] == focus:
            return info
    return FOCUSES[0]


def tidy_region(region):
    """A part of the picture as (x, y, w, h) in shares of it, kept inside it;
    None for what is no part worth the name (or all of the picture)."""
    try:
        x, y, w, h = [float(value) for value in region]
    except (TypeError, ValueError):
        return None
    x0, y0 = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
    x1, y1 = min(1.0, max(0.0, x + w)), min(1.0, max(0.0, y + h))
    if x1 - x0 < 0.05 or y1 - y0 < 0.05 or (x1 - x0 > 0.98 and y1 - y0 > 0.98):
        return None
    return (round(x0, 3), round(y0, 3), round(x1 - x0, 3), round(y1 - y0, 3))


_TEXT = {"type": "string"}
REVIEW_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "score", "strengths", "issues", "crop"],
    "properties": {
        "summary": dict(_TEXT, description="Two or three sentences: the overall verdict."),
        "score": {"type": "integer", "description": "1 to 10, for what is reviewed only."},
        "strengths": {"type": "array", "items": _TEXT,
                      "description": "What works and should be kept, one short sentence each."},
        "issues": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["title", "severity", "x", "y", "advice"],
            "properties": {
                "title": dict(_TEXT, description="The problem in a few words."),
                "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                "x": {"type": "number", "description": "0 (left edge) to 1 (right edge)."},
                "y": {"type": "number", "description": "0 (top edge) to 1 (bottom edge)."},
                "advice": dict(_TEXT, description="What to do about it in the 3D scene."),
            }}},
        "crop": dict(_TEXT, description="A better crop or format if there is one, else an "
                                        "empty string."),
    },
}


NOTE_LIMIT = 1000       # characters of the user's own wishes sent with a review


def tidy_note(note):
    """The user's wishes for a review as they are sent and kept."""
    return " ".join(str(note or "").split())[:NOTE_LIMIT]


def review_context(width, height, camera_lines=(), grids=(), focus="composition", region=None,
                   note=""):
    """The text sent next to the picture: what the panel already knows and
    what the user asked of this review."""
    lines = ["Review {} of this render ({} x {} pixels).".format(
        focus_info(focus)[2], width, height)]
    if region:
        x, y, w, h = region
        lines.append(
            "Review only the part of the picture inside this rectangle: from x={:.2f}, y={:.2f} "
            "to x={:.2f}, y={:.2f} (shares of the frame, origin at the top left corner). The "
            "second picture is a close-up of that part. The rest of the picture is context: "
            "keep every issue inside the rectangle, and give its point in the coordinates of "
            "the whole picture.".format(x, y, x + w, y + h))
    if camera_lines:
        lines.append("What the scene says about the camera this was rendered from:")
        lines += ["- " + line for line in camera_lines]
    if grids:
        lines.append("The artist composes with these guides, refer to them where it helps: "
                     + ", ".join(grids) + ".")
    note = tidy_note(note)
    if note:        # last, where it weighs most
        lines.append(
            "The artist's own wishes for this review, in their words. Follow them: look at "
            "what they ask about and leave alone what they tell you to leave alone, even "
            "where the instructions say otherwise:\n" + note)
    return "\n".join(lines)


def provider_info(provider):
    """(id, name, default model, endpoint, key prefixes) of a service; the
    first one for an id that is not known."""
    for info in PROVIDERS:
        if info[0] == provider:
            return info
    return PROVIDERS[0]


def guess_provider(key):
    """The service an API key looks like it belongs to, or None. The longer
    beginnings are tried first: 'sk-ant-' and 'sk-or-' also begin with 'sk-'."""
    key = (key or "").strip()
    pairs = [(prefix, info[0]) for info in PROVIDERS for prefix in info[4]]
    for prefix, provider in sorted(pairs, key=lambda pair: -len(pair[0])):
        if key.startswith(prefix):
            return provider
    return None


def review_request(key, image_b64, media_type, context, language,
                   provider="anthropic", model="", focus="composition", closeup=None):
    """(url, headers, body) of the review call to a service. closeup is the
    (base64 text, media type) of the part of the picture the review is about,
    sent after the picture itself."""
    _id, _name, default_model, url, _prefixes = provider_info(provider)
    provider = _id
    model = (model or "").strip() or default_model
    key = key.strip()
    _focus, _title, subject, judge = focus_info(focus)
    system = REVIEW_SYSTEM.replace("{language}", language).replace(
        "{max_issues}", str(MAX_ISSUES)).replace("{subject}", subject).replace("{judge}", judge)
    pictures = [(image_b64, media_type)] + ([tuple(closeup)] if closeup else [])
    if provider == "anthropic":
        body = {
            "model": model,
            "max_tokens": 16000,
            "output_config": {"effort": "high",
                              "format": {"type": "json_schema", "schema": REVIEW_SCHEMA}},
            "fallbacks": "default",
            "system": system,
            "messages": [{"role": "user", "content": [
                {"type": "image",
                 "source": {"type": "base64", "media_type": kind, "data": data}}
                for data, kind in pictures] + [{"type": "text", "text": context}]}],
        }
        headers = {"x-api-key": key, "anthropic-version": API_VERSION,
                   "anthropic-beta": FALLBACK_BETA, "content-type": "application/json"}
    elif provider == "gemini":
        # Only what the generateContent reference shows word for word is used:
        # one user turn of parts, JSON asked for by responseMimeType. The
        # schema travels in the text, and the answer is checked on arrival.
        prompt = "{}\n\nAnswer with one JSON object that follows this JSON schema:\n{}\n\n{}".format(
            system, json.dumps(REVIEW_SCHEMA), context)
        body = {
            "contents": [{"parts": [{"text": prompt}] + [
                {"inline_data": {"mime_type": kind, "data": data}} for data, kind in pictures]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "maxOutputTokens": 16000},
        }
        url = url.replace("{model}", model) + "?key=" + key
        headers = {"Content-Type": "application/json"}
    else:                                   # openai, xai, openrouter: the Responses API
        body = {
            "model": model,
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": [{"type": "input_text", "text": context}] + [
                    {"type": "input_image",
                     "image_url": "data:{};base64,{}".format(kind, data)}
                    for data, kind in pictures]},
            ],
            "text": {"format": {"type": "json_schema", "name": "composition_review",
                                "schema": REVIEW_SCHEMA, "strict": True}},
            "max_output_tokens": 16000,
        }
        headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    return url, headers, json.dumps(body).encode("utf-8")


def _clamp01(value):
    return min(1.0, max(0.0, float(value)))


def review_text(data, provider="anthropic"):
    """The text of the model's answer out of a service's response; raises
    ReviewError when the service declined, cut the answer short or sent none."""
    unreadable = ReviewError(tr("Review: the answer could not be read."))
    declined = ReviewError(tr("Review: the model declined to review this picture."))
    cut_off = ReviewError(tr("Review: the answer was cut off, try again."))
    if not isinstance(data, dict):
        raise unreadable
    try:
        if provider == "anthropic":
            if data.get("stop_reason") == "refusal":
                raise declined
            if data.get("stop_reason") == "max_tokens":
                raise cut_off
            for block in data.get("content") or []:
                if block.get("type") == "text":
                    return block.get("text") or ""
        elif provider == "gemini":
            blocked = (data.get("promptFeedback") or {}).get("blockReason")
            if blocked:
                raise ReviewError(tr("Review: the service blocked this picture ({}).")
                                  .format(blocked))
            candidate = (data.get("candidates") or [{}])[0]
            reason = candidate.get("finishReason")
            if reason == "MAX_TOKENS":
                raise cut_off
            parts = (candidate.get("content") or {}).get("parts") or []
            text = "".join(part.get("text") or "" for part in parts
                           if not part.get("thought"))
            if text:
                return text
            if reason and reason != "STOP":
                raise ReviewError(tr("Review: the service blocked this picture ({}).")
                                  .format(reason))
        else:                               # the Responses API
            if data.get("status") == "incomplete":
                reason = (data.get("incomplete_details") or {}).get("reason")
                raise declined if reason == "content_filter" else cut_off
            for item in data.get("output") or []:
                if item.get("type") != "message":
                    continue
                for part in item.get("content") or []:
                    if part.get("type") == "refusal":
                        raise declined
                    if part.get("type") == "output_text":
                        return part.get("text") or ""
    except AttributeError:                  # not the shape that was promised
        pass
    raise unreadable


def parse_review(data, provider="anthropic"):
    """The review out of a service's answer, tidied: {"summary", "score",
    "strengths", "issues": [{"title", "severity", "x", "y", "advice"}],
    "crop"}. Raises ReviewError when there is none."""
    text = review_text(data, provider).strip()
    if text.startswith("```"):              # a model that fences its JSON anyway
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        raw = json.loads(text)
        review = {
            "summary": str(raw["summary"]).strip(),
            "score": min(10, max(1, int(raw["score"]))),
            "strengths": [str(item).strip() for item in raw.get("strengths") or []
                          if str(item).strip()],
            "issues": [],
            "crop": str(raw.get("crop") or "").strip(),
        }
        for item in (raw.get("issues") or [])[:MAX_ISSUES]:
            severity = item.get("severity")
            review["issues"].append({
                "title": str(item["title"]).strip(),
                "severity": severity if severity in ("high", "medium", "low") else "medium",
                "x": _clamp01(item["x"]), "y": _clamp01(item["y"]),
                "advice": str(item["advice"]).strip(),
            })
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ReviewError(tr("Review: the answer could not be read."))
    return review


def review_rows(review):
    """A review as hint rows of the panel."""
    rows = [{"key": "summary", "level": "info", "fixes": [],
             "text": "{}/10. {}".format(review["score"], review["summary"])}]
    for index, issue in enumerate(review["issues"]):
        rows.append({"key": "issue{}".format(index), "fixes": [], "pin": index + 1,
                     "level": {"high": "bad", "medium": "warn"}.get(issue["severity"], "info"),
                     "text": "{}. {}: {}".format(index + 1, issue["title"], issue["advice"])})
    for index, text in enumerate(review["strengths"]):
        rows.append({"key": "strength{}".format(index), "level": "ok", "fixes": [], "text": text})
    if review["crop"]:
        rows.append({"key": "crop", "level": "info", "fixes": [],
                     "text": tr("Crop: ") + review["crop"]})
    return rows


def review_markdown(review, picture="", details=()):
    """A review as a text file to keep or pass on: Markdown, readable as
    plain text. details are lines for under the title (what was reviewed, by
    which model)."""
    lines = ["# " + tr("Render review") + (": " + picture if picture else ""), ""]
    lines += list(details) + ([""] if details else [])
    lines += ["**{}/10.** {}".format(review["score"], review["summary"]), ""]
    if review["issues"]:
        lines += ["## " + tr("Issues"), ""]
        marks = {"high": tr("high"), "medium": tr("medium"), "low": tr("low")}
        for index, issue in enumerate(review["issues"]):
            lines += ["{}. **{}** ({}). {}".format(
                index + 1, issue["title"], marks[issue["severity"]], issue["advice"])]
        lines.append("")
    if review["strengths"]:
        lines += ["## " + tr("What works"), ""]
        lines += ["- " + text for text in review["strengths"]] + [""]
    if review["crop"]:
        lines += ["## " + tr("Crop"), "", review["crop"], ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Themes (shared look of the AD Tools panels, see Layer Manager and Backdrop)
# ---------------------------------------------------------------------------
DARK = {
    "window": "#1f2125", "titlebar": "#17181b", "surface": "#262930",
    "hover": "#2f333b", "border": "#363a42", "text": "#e7e9ec",
    "text_dim": "#a3a9b3", "text_faint": "#6c727d", "icon_off": "#4d535d",
    "accent": "#2cc6ea", "accent_hover": "#55d4f2", "accent_pressed": "#1fa7c8",
    "accent_text": "#04222b", "select": "#1d4250", "pill": "#343841",
    "button": "#2d3138", "button_hover": "#383d46", "frozen": "#6cb6ff",
    "warn": "#f5a524", "danger": "#e5484d", "scroll": "#444a54", "ok": "#3ecf8e",
}
LIGHT = {
    "window": "#f3f4f6", "titlebar": "#e6e8eb", "surface": "#ffffff",
    "hover": "#eef1f4", "border": "#d8dbe0", "text": "#1d2126",
    "text_dim": "#555c68", "text_faint": "#959ca7", "icon_off": "#c2c7ce",
    "accent": "#0aa3c6", "accent_hover": "#0cb3d9", "accent_pressed": "#0889a6",
    "accent_text": "#ffffff", "select": "#d3f1f8", "pill": "#eaecef",
    "button": "#ffffff", "button_hover": "#eef1f4", "frozen": "#2f7fe0",
    "warn": "#b86e00", "danger": "#d13438", "scroll": "#c5cad1", "ok": "#1f9d63",
}
T = dict(DARK)                              # active theme, see apply_theme()


def max_is_dark():
    """True when the 3ds Max UI uses a dark colour scheme."""
    try:
        c = rt.colorMan.getColor(rt.name("background"))
        return (c.x + c.y + c.z) / 3.0 < 0.5
    except Exception:
        return True


def themed(css):
    """Replace @token@ placeholders with colours of the active theme."""
    for key, value in T.items():
        css = css.replace("@" + key + "@", value)
    return css


FONT_SIZES = (12, 13, 14, 16)                # of the text of the panel, px; the first is the design


def sized(css, size):
    """A stylesheet with every font made larger by as much as size is above
    the 12 px the panel is designed in."""
    grow = size - FONT_SIZES[0]
    if not grow:
        return css
    return re.sub(r'(\d+)px "Segoe UI"',
                  lambda match: '{}px "Segoe UI"'.format(int(match.group(1)) + grow), css)


STYLESHEET = """
QWidget#root { background-color: @window@; }
QScrollArea#scroll { background-color: @window@; border: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: @scroll@; border-radius: 3px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: @text_faint@; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QPushButton#mini:checked { border: 1px solid @accent@; color: @accent@; }
QPushButton#mini:disabled { color: @text_faint@; }
QLabel { color: @text@; font: 12px "Segoe UI"; background: transparent; }
QLabel#status { color: @text_faint@; font: 11px "Segoe UI"; }
QLabel#caption { color: @text_faint@; font: 11px "Segoe UI"; }
QLabel#heading { color: @text@; font: 600 12px "Segoe UI"; }
QPushButton#section {
    text-align: left; background: transparent; border: none; border-radius: 6px;
    padding: 3px 6px 3px 0; color: @text@; font: 600 12px "Segoe UI";
}
QPushButton#section:hover { background-color: @hover@; border: none; }
QPushButton#mini {
    padding: 3px 8px; min-height: 18px; border-radius: 6px; font: 11px "Segoe UI";
}
QFrame#card {
    background-color: @surface@; border: 1px solid @border@; border-radius: 8px;
}
QPushButton {
    background-color: @button@; color: @text@;
    border: 1px solid @border@; border-radius: 7px;
    padding: 6px 12px; font: 12px "Segoe UI";
}
QPushButton:hover { background-color: @button_hover@; border: 1px solid @text_faint@; }
QPushButton:pressed { background-color: @hover@; }
QPushButton#row {
    text-align: left; background: transparent; color: @text_dim@;
    border: 1px solid transparent; border-radius: 6px; padding: 5px 8px;
}
QPushButton#row:hover { background-color: @hover@; border: 1px solid transparent; color: @text@; }
QPushButton#row:checked {
    background-color: @select@; color: @text@; border: 1px solid @accent@;
    font: 600 12px "Segoe UI";
}
QPushButton#flat {
    border: none; background: transparent; border-radius: 6px; padding: 0;
    min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px;
}
QPushButton#flat:hover { background-color: @hover@; border: none; }
QPushButton#step { padding: 0; border-radius: 6px; min-width: 20px; max-width: 20px; }
QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {
    background-color: @window@; color: @text@;
    border: 1px solid @border@; border-radius: 6px;
    padding: 3px 6px; min-height: 18px; font: 12px "Segoe UI";
    selection-background-color: @accent@; selection-color: @accent_text@;
}
QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover, QPlainTextEdit:hover {
    border: 1px solid @text_faint@;
}
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border: 1px solid @accent@;
}
QComboBox QAbstractItemView {
    background-color: @surface@; color: @text@; border: 1px solid @border@;
    selection-background-color: @select@; selection-color: @text@; outline: none;
}
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: @pill@; }
QSlider::sub-page:horizontal { height: 4px; border-radius: 2px; background: @accent@; }
QSlider::handle:horizontal {
    width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: @text@;
}
"""

TITLEBAR_STYLE = """
QWidget#titlebar { background-color: @titlebar@; }
QLabel#title { color: @text@; font: 600 12px "Segoe UI"; background: transparent; }
QLabel#version { color: @text_faint@; font: 11px "Segoe UI"; background: transparent; }
QPushButton { border: none; background: transparent; border-radius: 5px; }
QPushButton:hover { background-color: @hover@; }
QPushButton#close:hover { background-color: @danger@; }
QPushButton#language { color: @text_dim@; font: 600 10px "Segoe UI"; }
"""

MENU_STYLE = """
QMenu {
    background-color: @surface@; color: @text@;
    border: 1px solid @border@; border-radius: 8px;
    padding: 5px; font: 12px "Segoe UI";
}
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 5px; }
QMenu::item:selected { background-color: @select@; color: @text@; }
QMenu::item:checked { color: @accent@; }
QMenu::item:disabled { color: @text_faint@; }
QMenu::indicator { width: 0; }
"""


# ---------------------------------------------------------------------------
# Vector icons (24x24 stroke icons, drawn with QtSvg so they stay sharp)
# ---------------------------------------------------------------------------
ICONS = {
    "grid": '<rect x="3" y="3" width="18" height="18" rx="2"/>'
            '<path d="M9 3v18M15 3v18M3 9h18M3 15h18"/>',
    "flip": '<path d="M12 3v18"/><path d="M8 8l-4 4 4 4"/><path d="M16 8l4 4-4 4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "chevron_right": '<path d="M9 6l6 6-6 6"/>',
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2'
           'M4.900 4.900l1.400 1.400M17.700 17.700l1.400 1.400M19.100 4.900l-1.400 1.400'
           'M6.300 17.700l-1.400 1.400"/>',
    "moon": '<path d="M21 12.800A9 9 0 1 1 11.200 3a7 7 0 0 0 9.800 9.800z"/>',
}
SVG_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{color}" stroke-width="{width}" stroke-linecap="round" '
    'stroke-linejoin="round">{body}</svg>'
)
_renderers = {}


def svg_renderer(name, color, width=2.0):
    key = (name, color, width)
    renderer = _renderers.get(key)
    if renderer is None:
        data = SVG_TEMPLATE.format(color=color, width=width, body=ICONS[name])
        renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(data.encode("utf-8")))
        _renderers[key] = renderer
    return renderer


def make_icon(name, color, size=16):
    """QIcon for buttons; rendered oversized so it stays crisp on HiDPI."""
    scale = 4
    pixmap = QtGui.QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    try:
        svg_renderer(name, color).render(
            painter, QtCore.QRectF(0, 0, size * scale, size * scale))
    finally:
        painter.end()
    return QtGui.QIcon(pixmap)


# ---------------------------------------------------------------------------
# The viewport the grids are drawn over
# ---------------------------------------------------------------------------
def fit_frame(width, height):
    """Render frame inside a viewport of the given size: (left, top, w, h)."""
    try:
        aspect = float(rt.renderWidth) * float(rt.renderPixelAspect) / float(rt.renderHeight)
    except Exception:
        aspect = 4.0 / 3.0
    w, h = float(width), float(height)
    if h <= 0 or aspect <= 0:
        return (0.0, 0.0, w, h)
    if w / h > aspect:
        w = h * aspect
    else:
        h = w / aspect
    return ((width - w) / 2.0, (height - h) / 2.0, w, h)


def target_viewport():
    """Index of the viewport the grids go on, or None: the active one when it
    looks through a camera, else the first camera view of the layout (the
    grids stay on the shot while the user works in a top or side view), else
    the active one (a perspective view can be composed too)."""
    try:
        camera = rt.name("view_camera")
        active = int(rt.viewport.activeViewport)
        if rt.viewport.getType(index=active) == camera:
            return active
        for index in range(1, int(rt.viewport.numViews) + 1):
            if rt.viewport.getType(index=index) == camera:
                return index
        return active
    except Exception:
        return None


def viewport_rect(main_window, index=None):
    """Screen rectangle of a viewport (the active one without an index) as a
    QRect, or None."""
    try:
        hwnd = int(rt.viewport.getHWnd() if index is None
                   else rt.viewport.getHWnd(index=index))
    except Exception:
        return None
    if not hwnd:
        return None
    try:
        widget = QtWidgets.QWidget.find(hwnd)
    except Exception:
        widget = None
    if widget is not None:
        return QtCore.QRect(widget.mapToGlobal(QtCore.QPoint(0, 0)), widget.size())
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return None
    ratio = main_window.devicePixelRatioF() or 1.0     # native pixels -> Qt units
    return QtCore.QRect(int(r.left / ratio), int(r.top / ratio),
                        int((r.right - r.left) / ratio), int((r.bottom - r.top) / ratio))


def show_safe_frame():
    """The grids are fitted to the render frame, which the viewport only
    shows exactly with Safe Frames on. displaySafeFrames is the switch of the
    active viewport, so it is only touched when the grids are on that one."""
    try:
        if target_viewport() == int(rt.viewport.activeViewport) \
                and not rt.displaySafeFrames:
            rt.displaySafeFrames = True
            rt.redrawViews()
    except Exception:
        pass


def view_camera():
    """Camera the viewport with the grids looks through, or None."""
    index = target_viewport()
    if index is None:
        return None
    try:
        return rt.viewport.getCamera(index=index)
    except Exception:
        return None


def _vec(point):
    return (float(point.x), float(point.y), float(point.z))


def units_per_metre():
    """System units in a metre, None when 3ds Max will not say."""
    try:
        return float(rt.units.decodeValue("1m"))
    except Exception:
        return None


def camera_axes(cam):
    """(right, view direction, position) of a camera node as tuples: a camera
    looks down its local -Z with +X to the right."""
    tm = cam.transform
    back = _vec(tm.row3)
    return _vec(tm.row1), (-back[0], -back[1], -back[2]), _vec(tm.row4)


def auto_tilt_prop(cam):
    for name in AUTO_TILT_PROPS:
        if rt.isProperty(cam, name):
            return name
    return None


def read_camera(cam):
    """The `info` camera_hints() works on."""
    right, direction, pos = camera_axes(cam)
    pitch, roll = camera_angles(right, direction)
    try:
        fov = float(cam.fov)
    except Exception:
        fov = float(rt.viewport.getFOV())
    prop = auto_tilt_prop(cam)
    scale = units_per_metre()
    return {
        "name": str(cam.name), "pitch": pitch, "roll": roll, "fov": fov,
        "can_correct": prop is not None,
        "corrected": bool(rt.getProperty(cam, prop)) if prop else False,
        "height_m": pos[2] / scale if scale else None,
    }


def _aim(cam, direction):
    """Turn a camera to look along `direction` with a level horizon, where it
    stands. False when the direction is straight up or down."""
    axes = level_axes(direction)
    if axes is None:
        return False
    d = _unit(direction)
    right, up = axes
    cam.transform = rt.Matrix3(rt.Point3(*right), rt.Point3(*up),
                               rt.Point3(-d[0], -d[1], -d[2]), cam.transform.row4)
    return True


FIX_LABELS = {"level_roll": "level the horizon", "level_pitch": "level the camera",
              "auto_tilt": "correct the verticals"}


def fix_camera(cam, action):
    """Apply a fix of camera_hints() as one undo step. True when done."""
    done = False
    with pymxs.undo(True, "Composer: " + FIX_LABELS[action]):
        _right, direction, pos = camera_axes(cam)
        target = getattr(cam, "target", None)
        if action == "auto_tilt":
            prop = auto_tilt_prop(cam)
            if prop:
                rt.setProperty(cam, prop, True)
                done = True
        elif action == "level_roll":
            controller = cam.controller
            if target is not None and rt.isProperty(controller, "Roll_Angle"):
                controller.Roll_Angle = 0.0     # a camera with a target: the look-at roll
                done = True
            else:
                done = _aim(cam, direction)
        elif action == "level_pitch":
            if target is not None:              # bring the target to the camera's height
                point = target.pos
                target.pos = rt.Point3(point.x, point.y, pos[2])
                done = True
            else:
                done = _aim(cam, (direction[0], direction[1], 0.0))
    rt.redrawViews()
    return done


FLIP_AXES = ("x", "y", "z")
# Lens properties that look the other way once a camera is on the other side.
HORIZONTAL_LENS_PROPS = ("horizontalShift", "horizontalTilt",                 # Corona Camera
                         "horizontal_shift", "horizontal_tilt_correction")    # Physical


def flip_point(point, pivot, axis):
    """A point moved to the other side of the world axis through `pivot`:
    across the upright plane that holds an X or Y axis, or half way round an
    upright Z axis."""
    x, y, z = point
    px, py, _pz = pivot
    if axis == "x":
        return (x, 2.0 * py - y, z)
    if axis == "y":
        return (2.0 * px - x, y, z)
    return (2.0 * px - x, 2.0 * py - y, z)


def lens_props(cam):
    """The sideways shift and tilt properties this camera has, each once:
    MAXScript also answers isProperty for spellings of the same property
    (Corona Camera takes horizontal_shift for horizontalShift; seen in 3ds
    Max 2026), so they are matched against the camera's own list."""
    try:
        own = set(str(name) for name in rt.getPropNames(cam))
    except Exception:
        return []
    return [prop for prop in HORIZONTAL_LENS_PROPS if prop in own]


def flip_vector(vector, axis):
    x, y, z = vector
    if axis == "x":
        return (x, -y, z)
    if axis == "y":
        return (-x, y, z)
    return (-x, -y, z)


def flip_rows(rows, pivot, axis):
    """The rows of a camera's transform once it stands on the other side of
    the axis and looks at the same point from there at the same angle. Up
    and the view direction move with it; the right side is worked out anew,
    so the picture is a view from there, never a mirrored image."""
    _right, up, back, pos = rows
    up, back = flip_vector(up, axis), flip_vector(back, axis)
    right = (up[1] * back[2] - up[2] * back[1], up[2] * back[0] - up[0] * back[2],
             up[0] * back[1] - up[1] * back[0])
    return (right, up, back, flip_point(pos, pivot, axis))


def flip_camera(cam, axis, pivot):
    """Move a camera node to the other side of the axis through pivot (a
    point of the world), as one undo step. A camera with a target takes its
    target along; across X or Y its roll and the sideways shift and tilt of
    its lens turn the other way, as a view from the other side has them."""
    if axis not in FLIP_AXES:
        raise ValueError(axis)
    across = axis != "z"                    # a reflection, not a half turn
    with pymxs.undo(True, "Composer: flip the camera"):
        target = getattr(cam, "target", None)
        if target is not None:
            # A look-at controller aims the camera: move the two ends.
            target.pos = rt.Point3(*flip_point(_vec(target.pos), pivot, axis))
            cam.pos = rt.Point3(*flip_point(_vec(cam.pos), pivot, axis))
            controller = cam.controller
            if across and rt.isProperty(controller, "roll_angle"):
                controller.roll_angle = -float(controller.roll_angle)
        else:
            tm = cam.transform
            rows = flip_rows((_vec(tm.row1), _vec(tm.row2), _vec(tm.row3), _vec(tm.row4)),
                             pivot, axis)
            cam.transform = rt.Matrix3(*[rt.Point3(*row) for row in rows])
        if across:
            for prop in lens_props(cam):
                value = rt.getProperty(cam, prop)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    rt.setProperty(cam, prop, -value)
    rt.redrawViews()


def camera_aim_point(cam):
    """The camera's pivot for a flip: the point it looks at, its target, else
    the point at its target distance straight ahead (Free and Physical
    cameras keep one). None when there is neither."""
    target = getattr(cam, "target", None)
    if target is not None:
        return _vec(target.pos)
    _right, direction, pos = camera_axes(cam)
    distance = None
    for prop in ("targetDistance", "target_distance"):
        if rt.isProperty(cam, prop):
            try:
                distance = float(rt.getProperty(cam, prop))
                break
            except Exception:
                pass
    if not distance or distance <= 0:
        return None
    return tuple(p + d * distance for p, d in zip(pos, direction))


def chosen_camera():
    """The camera to flip: one selected in the scene, else the one the
    viewport with the grids looks through."""
    for node in rt.selection:
        if rt.superClassOf(node) == rt.camera:
            return node
    return view_camera()


def render_aspect():
    try:
        return float(rt.renderWidth) * float(rt.renderPixelAspect) / float(rt.renderHeight)
    except Exception:
        return 4.0 / 3.0


def read_view():
    """The `view` of the viewport with the grids, None when it cannot be
    read: viewport.getTM / getFOV answer for the active viewport, so that has
    to be the one, and it has to look through a camera (its field of view is
    then the width of the render frame; checked against gw.wTransPoint)."""
    try:
        index = target_viewport()
        if index is None or index != int(rt.viewport.activeViewport) \
                or rt.viewport.getType() != rt.name("view_camera"):
            return None
        tm = rt.viewport.getTM()
        fov = float(rt.viewport.getFOV())
        return {"rows": (_vec(tm.row1), _vec(tm.row2), _vec(tm.row3), _vec(tm.row4)),
                "tan": math.tan(math.radians(fov) / 2.0), "aspect": render_aspect()}
    except Exception:
        return None


def subjects():
    """Selected things to place: the top nodes of the selection (a group or
    a parent stands for what hangs on it), without cameras, lights and
    their targets."""
    nodes = list(rt.selection)
    handles = set(int(rt.getHandleByAnim(node)) for node in nodes)
    result = []
    for node in nodes:
        parent = node.parent
        if parent is not None and int(rt.getHandleByAnim(parent)) in handles:
            continue
        if rt.superClassOf(node) in (rt.camera, rt.light) \
                or rt.classOf(node) == rt.Targetobject:
            continue
        result.append(node)
    return result


def world_corners(node):
    """The eight corners of the world box of a node with all that hangs on it."""
    low, high = None, None
    stack = [node]
    while stack:
        item = stack.pop()
        stack.extend(list(item.children))
        a, b = _vec(item.min), _vec(item.max)
        low = a if low is None else tuple(min(low[i], a[i]) for i in range(3))
        high = b if high is None else tuple(max(high[i], b[i]) for i in range(3))
    return [(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1])
            for z in (low[2], high[2])]


def frame_items(view, limit=5000):
    """([(name, box in the frame)], [node]) of the visible geometry in front
    of the camera; at most `limit` objects are looked at."""
    items, nodes = [], []
    looked = 0
    for node in rt.objects:
        if rt.superClassOf(node) != rt.GeometryClass or node.isHidden:
            continue
        looked += 1
        if looked > limit:
            break
        low, high = _vec(node.min), _vec(node.max)
        box = frame_box(view, [(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1])
                               for z in (low[2], high[2])])
        if box is None:                     # reaches behind the camera: the room, not a thing
            continue
        items.append((str(node.name), box))
        nodes.append(node)
    return items, nodes


def format_length(value):
    """A length of the scene in the display units of 3ds Max."""
    try:
        return str(rt.units.formatValue(float(value)))
    except Exception:
        return "{:.1f}".format(value)


def move_node(node, move):
    """Move a node along the floor as one undo step."""
    with pymxs.undo(True, "Composer: move to the grid"):
        rt.move(node, rt.Point3(move[0], move[1], 0.0))
    rt.redrawViews()


# ---------------------------------------------------------------------------
# Render review: the picture, the call, the answers kept on this computer
# ---------------------------------------------------------------------------
def encode_image(path, max_edge=REVIEW_MAX_EDGE, region=None):
    """A render ready to send: (base64 text, media type, (width, height) of
    the original). Scaled down to max_edge on the long side and saved as
    JPEG; the picture on disk is not touched. With a region (x, y, w, h in
    shares of the picture) only that part is sent."""
    image = QtGui.QImage(path)
    if image.isNull():
        raise ReviewError(tr("Review: this file cannot be read as a picture "
                             "(save the render as JPG or PNG)."))
    size = (image.width(), image.height())
    if region:
        x, y, w, h = region
        image = image.copy(int(round(x * size[0])), int(round(y * size[1])),
                           max(1, int(round(w * size[0]))), max(1, int(round(h * size[1]))))
    if max(image.width(), image.height()) > max_edge:
        image = image.scaled(max_edge, max_edge, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    data = QtCore.QByteArray()
    buffer = QtCore.QBuffer(data)
    buffer.open(QtCore.QIODevice.WriteOnly)
    try:
        if not image.save(buffer, "JPG", 90):
            raise ReviewError(tr("Review: the picture could not be prepared."))
    finally:
        buffer.close()
    return bytes(data.toBase64().data()).decode("ascii"), "image/jpeg", size


def cert_not_after(der):
    """Expiry of a DER-encoded X.509 certificate as a naive UTC datetime, or
    None when it cannot be read. Walks the ASN.1 by hand down to
    tbsCertificate.validity.notAfter (RFC 5280, 4.1): the ssl module has no
    public call that decodes a certificate it did not receive from a peer."""
    def item(pos):
        tag = der[pos]
        length = der[pos + 1]
        pos += 2
        if length & 0x80:
            count = length & 0x7F
            length = int.from_bytes(der[pos:pos + count], "big")
            pos += count
        return tag, pos, pos + length

    try:
        _tag, start, _end = item(0)                 # Certificate
        _tag, start, _end = item(start)             # tbsCertificate
        tag, _body, end = item(start)
        if tag == 0xA0:                             # [0] version, optional
            tag, _body, end = item(end)
        pos = end                                   # after serialNumber
        for _ in range(2):                          # signature, issuer
            _tag, _body, pos = item(pos)
        _tag, start, _end = item(pos)               # validity
        _tag, _body, end = item(start)              # notBefore
        tag, body, end = item(end)                  # notAfter
        text = bytes(der[body:end]).decode("ascii")
        if tag == 0x17:                             # UTCTime YYMMDDHHMMSSZ
            year = int(text[:2])
            text = str(2000 + year if year < 50 else 1900 + year) + text[2:]
        return datetime.datetime(int(text[0:4]), int(text[4:6]), int(text[6:8]),
                                 int(text[8:10]), int(text[10:12]), int(text[12:14]))
    except Exception:
        return None


_tls_context = None


def tls_context():
    """SSL context with the Windows certificate stores minus the expired
    certificates, or None (the Python default) where that is not possible.

    The default context loads every certificate of the stores; an expired
    one on the way to the root makes OpenSSL give up with 'certificate has
    expired' although a valid chain exists (seen in 3ds Max 2024 and 2026,
    see Backdrop)."""
    global _tls_context
    if _tls_context is None:
        try:
            import ssl
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)   # verifies host and chain
            now = datetime.datetime.utcnow()
            loaded = 0
            for store in ("ROOT", "CA"):
                for der, encoding, trust in ssl.enum_certificates(store):
                    if encoding != "x509_asn":
                        continue
                    if trust is not True and "1.3.6.1.5.5.7.3.1" not in trust:
                        continue                    # not trusted for server authentication
                    expires = cert_not_after(der)
                    if expires is not None and expires < now:
                        continue
                    try:
                        context.load_verify_locations(cadata=der)
                        loaded += 1
                    except Exception:
                        pass
            _tls_context = context if loaded else False
        except Exception:
            _tls_context = False
    return _tls_context or None


API_ERRORS = {401: "Review: the API key was not accepted.",
              402: "Review: no credit left on this API key.",
              403: "Review: this API key may not use the model.",
              413: "Review: the picture is too large to send.",
              429: "Review: too many requests or no credit left, try again later.",
              529: "Review: the service is overloaded, try again in a minute."}


def api_call(url, headers, body):
    """JSON answer of the review call; raises ReviewError with a message for
    the status line."""
    import urllib.error
    import urllib.request
    try:
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=REVIEW_TIMEOUT,
                                    context=tls_context()) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        message = tr(API_ERRORS[e.code]) if e.code in API_ERRORS else None
        if message is None:
            try:                            # {"type": "error", "error": {"message": ...}}
                detail = json.loads(e.read().decode("utf-8"))["error"]["message"]
            except Exception:
                detail = ""
            if e.code >= 500:
                message = tr("Review: the service failed ({}), try again.").format(e.code)
            else:
                message = tr("Review: error {}. {}").format(e.code, detail).strip()
        raise ReviewError(message)
    except Exception as e:
        raise ReviewError(tr("Review: no answer ({}).").format(e))


def request_review(key, image_b64, media_type, context, language,
                   provider="anthropic", model="", focus="composition", closeup=None):
    answer = api_call(*review_request(key, image_b64, media_type, context, language,
                                      provider, model, focus, closeup))
    return parse_review(answer, provider)


def cache_path():
    """Reviews are kept on this computer: asking again costs money."""
    custom = os.environ.get("COMPOSER_CACHE")       # the tests use their own
    if custom:
        return custom
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "AD Tools", "Composer", "reviews.json")


GAMMA_DEFAULT = 2.2
GAMMA_RANGE = (1.0, 3.0)


def tidy_gamma(value):
    try:
        gamma = float(value)
    except (TypeError, ValueError):
        return GAMMA_DEFAULT
    if not GAMMA_RANGE[0] <= gamma <= GAMMA_RANGE[1]:
        return GAMMA_DEFAULT
    return round(gamma, 2)


def gamma_table(gamma):
    """The 256 values of a channel raised to 1 / gamma: what turns the linear
    picture 3ds Max hands out into one that looks as the viewport does."""
    return bytes(bytearray(int(round(255.0 * (i / 255.0) ** (1.0 / gamma))) for i in range(256)))


def bitmap_image(bitmap, name, gamma=1.0):
    """A 3ds Max bitmap as a QImage, or None. It goes through a file next to
    the saved reviews: MAXScript has no quicker way to hand its pixels over.
    The gamma is put on here, on the bytes of that file: neither
    gw.getViewportDib gammaCorrect: nor save gamma: changes what is written
    (tried in 3ds Max 2026)."""
    if bitmap is None:
        return None
    path = os.path.join(os.path.dirname(cache_path()), name)
    try:
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        bitmap.filename = path
        rt.save(bitmap)
        rt.close(bitmap)
        if abs(gamma - 1.0) < 0.005:
            image = QtGui.QImage(path)
        else:
            with open(path, "rb") as f:
                data = f.read()
            start = int.from_bytes(data[10:14], "little")   # where a BMP keeps its pixels
            image = QtGui.QImage.fromData(data[:start] + data[start:].translate(gamma_table(gamma)),
                                          "BMP")
    except Exception as e:
        print("Composer: could not read a picture from 3ds Max ({})".format(e))
        return None
    return None if image.isNull() else image


def viewport_image(gamma=1.0):
    """What the active viewport shows now (gw.getViewportDib), or None."""
    try:
        return bitmap_image(rt.gw.getViewportDib(), "viewport.bmp", gamma)
    except Exception as e:
        print("Composer: no picture of the viewport ({})".format(e))
        return None


def frame_buffer_image(gamma=1.0):
    """(picture, where it is from) of what was rendered last: the frame
    buffer of Corona or of V-Ray when one of them is the renderer, else the
    last picture rendered by 3ds Max. (None, name) when there is nothing."""
    renderer = str(rt.classOf(rt.renderers.current)).lower()
    bitmap, source = None, "3ds Max"
    try:
        if "corona" in renderer:
            source = "Corona"
            # <value>getVfbContent <integer>channel <boolean>toneMapping <boolean>renderStamp
            bitmap = rt.CoronaRenderer.CoronaFp.getVfbContent(0, True, False)
        elif "v_ray" in renderer or "vray" in renderer:
            source = "V-Ray"
            bitmap = rt.execute("vrayVFBGetChannelBitmap 1")     # channels count from 1
        if bitmap is None:
            bitmap = rt.GetLastRenderedImage()
    except Exception as e:
        print("Composer: no picture from the frame buffer ({})".format(e))
        return None, source
    image = bitmap_image(bitmap, "framebuffer.bmp", gamma)  # it comes linear, as the viewport
    if image is not None and image.width() <= 64 and image.height() <= 64:
        image = None                    # what an empty Corona frame buffer hands out
    return image, source


def review_id(path, language, provider="anthropic", model="", focus="composition",
              region=None, note=""):
    """Names a review of this very file (as it is on disk now) in a language
    by a model of a service, of one kind and of one part of the picture,
    asked for with the user's own wishes."""
    try:
        stamp = "{}|{}".format(os.path.getmtime(path), os.path.getsize(path))
    except OSError:
        stamp = ""
    text = "|".join((os.path.normcase(os.path.abspath(path)), stamp, language))
    if (provider, model) != ("anthropic", ""):
        text += "|{}|{}".format(provider, model)
    note = tidy_note(note)
    if focus != "composition" or region or note:    # the plain review keeps the name it had
        text += "|{}|{}".format(focus, ",".join(str(value) for value in region or ()))
    if note:
        text += "|" + note
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def load_cache():
    try:
        with open(cache_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    try:
        path = cache_path()
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=1)
    except OSError as e:
        print("Composer: could not save the review ({})".format(e))


class Reviewer(QtCore.QObject):
    """Runs the review call off the UI thread; only plain Python happens
    there, the result comes back to the panel through a queued signal."""
    done = QtCore.Signal(str, object, str)          # review id, review or None, error

    def start(self, ident, key, image_b64, media_type, context, language,
              provider="anthropic", model="", focus="composition", closeup=None):
        thread = threading.Thread(
            target=self._run,
            args=(ident, key, image_b64, media_type, context, language, provider, model,
                  focus, closeup))
        thread.daemon = True
        thread.start()

    def _run(self, ident, key, image_b64, media_type, context, language, provider, model,
             focus, closeup):
        try:
            # Looked up at call time, so the tests can stand in for the network.
            review = request_review(key, image_b64, media_type, context, language,
                                    provider, model, focus=focus, closeup=closeup)
            self.done.emit(ident, review, "")
        except Exception as e:
            self.done.emit(ident, None, str(e))


class Button(QtWidgets.QPushButton):
    """A push button that takes a click anywhere on it. Qt 5.15 (3ds Max
    2021 - 2024) counts a click on the padding a stylesheet gives a button as
    a miss (QTBUG-86587; tried: a click 3 px from the edge of a 30 x 26
    button is lost in 3ds Max 2024, taken in 2026)."""

    def hitButton(self, pos):
        return self.rect().contains(pos)


class GridOverlay(QtWidgets.QWidget):
    """Transparent, click-through window kept over the viewport; it paints
    the grids with Qt (smooth lines, any colour and width)."""

    def __init__(self, main_window):
        super(GridOverlay, self).__init__(main_window)
        self.setObjectName(OVERLAY_NAME)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint
                            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._main = main_window
        self.items = []                     # [(grid key, colour, variant)] to draw
        self.marks = []                     # [(u, v, to u, to v)]: objects and where they belong
        self.pins = []                      # [(u, v, number, severity)]: issues of a review
        self.selected = None                # the number of the pin picked in the panel
        self.region = None                  # (x, y, w, h): the part a review is about
        self.crop_layer = CropLayer(self)   # under the pins: made first
        self.pin_layer = PinLayer(self)
        self.opacity = 1.0
        self.line_width = 1.0
        self.divs = (4, 4)
        self.crop = 1.0
        self.crop_scale = 1.0
        self.crop_shift = (0.0, 0.0)
        self.mirror = False                 # show the viewport flipped left to right
        self.mirror_gamma = GAMMA_DEFAULT   # put on its picture, which comes linear
        self._mirror_image = None           # its picture, already flipped
        self._mirror_tick = 0
        self._frame = (0.0, 0.0, 1.0, 1.0)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(FOLLOW_INTERVAL_MS)
        self._timer.timeout.connect(self.follow_viewport)

    def set_items(self, items):
        self.items = list(items)
        self._show_or_hide()

    def set_mirror(self, on):
        """Show the viewport flipped left to right: a picture of it, taken
        again every few ticks, painted over it with everything this window
        draws flipped the same way. The viewport itself is not changed."""
        self.mirror = bool(on)
        self._mirror_image = None
        self._mirror_tick = 0
        self._show_or_hide()

    def grab_mirror(self):
        image = viewport_image(self.mirror_gamma)
        self._mirror_image = image.mirrored(True, False) if image is not None else None
        self.update()

    def set_pins(self, pins, selected=None, region=None):
        self.pins = list(pins)
        self.selected = selected
        self.region = region
        self._show_or_hide()

    def _show_or_hide(self):
        if self.items or self.pins or self.region or self.mirror:
            self.follow_viewport()
            self._timer.start()
        else:
            self._timer.stop()
            self.hide()
        self._place_pins()
        self.update()

    def hide(self):
        self.pin_layer.hide()
        self.crop_layer.hide()
        super(GridOverlay, self).hide()

    def _place_pins(self):
        """Keep the layers that take the mouse (the outline of the crop, the
        pins) over this window, on show with it."""
        layer = self.crop_layer
        left, top, w, h = self._frame
        if self.isVisible() and w > 0 and h > 0 and any(i[0] == "crop" for i in self.items):
            crop = crop_rect(w / h, self.crop, self.crop_scale, self.crop_shift)
            if self.mirror:                 # the layers lie where the flipped picture has them
                crop = (1.0 - crop[0] - crop[2],) + tuple(crop[1:])
            layer.flip = self.mirror
            layer.place(self.geometry(), self._frame, crop, self.crop_shift)
            if not layer.isVisible():
                layer.show()
                if self.pin_layer.isVisible():      # the pins stay on top
                    self.pin_layer.raise_()
        elif layer.isVisible():
            layer.hide()
        layer = self.pin_layer
        if self.isVisible() and self.pins:
            pins = [(1.0 - u, v, number, severity) for u, v, number, severity in self.pins] \
                if self.mirror else self.pins
            layer.place(self.geometry(), self._frame, pins, self.selected)
            if not layer.isVisible():
                layer.show()
        elif layer.isVisible():
            layer.hide()

    def set_marks(self, marks):
        marks = list(marks)
        if marks != self.marks:
            self.marks = marks
            self.update()

    def follow_viewport(self):
        """Stay exactly over the viewport as it moves or changes."""
        index = target_viewport()
        rect = viewport_rect(self._main, index) if index is not None else None
        if rect is None or rect.width() < 4 or rect.height() < 4 \
                or not self._main.isVisible() or self._main.isMinimized():
            self.hide()
            return
        frame = fit_frame(rect.width(), rect.height())
        if rect != self.geometry():
            self.setGeometry(rect)
        if frame != self._frame:
            self._frame = frame
            self.update()
        if not self.isVisible():
            self.show()
        self._place_pins()
        if self.mirror:                     # a fresh picture every other tick
            if self._mirror_tick % 2 == 0:
                self.grab_mirror()
            self._mirror_tick += 1

    def paint(self, painter, frame, pins=True):
        """Draw the grids into the frame (left, top, w, h) of the painter."""
        left, top, w, h = frame
        if w <= 0 or h <= 0:
            return
        aspect = w / h
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setOpacity(self.opacity)
        painter.setBrush(Qt.NoBrush)
        for key, color, variant in self.items:
            if key == "crop":               # what the crop cuts off is shaded
                x, y, cw, ch = crop_rect(aspect, self.crop, self.crop_scale, self.crop_shift)
                outer = QtGui.QPainterPath()
                outer.addRect(QtCore.QRectF(left, top, w, h))
                inner = QtGui.QPainterPath()
                inner.addRect(QtCore.QRectF(left + x * w, top + y * h, cw * w, ch * h))
                painter.fillPath(outer.subtracted(inner), QtGui.QColor(0, 0, 0, 120))
            for points, closed, dim in grid_shapes(key, aspect, variant, self.divs, self.crop,
                                                   self.crop_scale, self.crop_shift):
                pen_color = QtGui.QColor(color)
                if dim:
                    pen_color.setAlpha(110)
                pen = QtGui.QPen(pen_color)
                pen.setWidthF(self.line_width)
                painter.setPen(pen)
                polygon = QtGui.QPolygonF(
                    [QtCore.QPointF(left + x * w, top + y * h) for x, y in points])
                if closed:
                    painter.drawPolygon(polygon)
                else:
                    painter.drawPolyline(polygon)
        # Selected objects: a ring where each sits, a line to where it belongs.
        painter.setOpacity(1.0)
        color = QtGui.QColor(MARK_COLOR)
        for u, v, to_u, to_v in self.marks:
            here = QtCore.QPointF(left + u * w, top + v * h)
            there = QtCore.QPointF(left + to_u * w, top + to_v * h)
            for pen_color, width in ((QtGui.QColor(0, 0, 0, 150), 4.0), (color, 2.0)):
                pen = QtGui.QPen(pen_color)
                pen.setWidthF(width)
                painter.setPen(pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawLine(here, there)
                painter.drawEllipse(here, 6.0, 6.0)
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 150)))
            painter.setBrush(color)
            painter.drawEllipse(there, 4.0, 4.0)
            painter.setBrush(Qt.NoBrush)
        # The part of the picture a review is about.
        if self.region:
            x, y, rw, rh = self.region
            rect = QtCore.QRectF(left + x * w, top + y * h, rw * w, rh * h)
            for pen_color, width, style in ((QtGui.QColor(0, 0, 0, 150), 3.0, Qt.SolidLine),
                                            (color, 1.5, Qt.DashLine)):
                pen = QtGui.QPen(pen_color)
                pen.setWidthF(width)
                pen.setStyle(style)
                painter.setPen(pen)
                painter.drawRect(rect)
        if pins:
            paint_pins(painter, frame, self.pins, self.selected)
        painter.setBrush(Qt.NoBrush)

    def paintEvent(self, event):
        # A Python exception while a QPainter is active crashes Max: always end it.
        painter = QtGui.QPainter(self)
        try:
            if self.mirror and self._mirror_image is not None:
                painter.drawImage(QtCore.QRectF(self.rect()), self._mirror_image)
                left, _top, w, _h = self._frame     # the grids flip with the picture
                painter.translate(2.0 * left + w, 0.0)
                painter.scale(-1.0, 1.0)
            self.paint(painter, self._frame, pins=False)    # on screen the pin layer has them
        except Exception as e:
            print("Composer: drawing failed ({})".format(e))
        finally:
            painter.end()


PIN_RADIUS = 11.0


def paint_pins(painter, frame, pins, selected=None, scale=1.0):
    """Issues of the render review as numbered pins in the frame (left, top,
    w, h) of the painter; the selected one gets a ring."""
    left, top, w, h = frame
    fills = {"high": "#e5484d", "medium": "#f5a524", "low": "#8b93a1"}
    radius = PIN_RADIUS * scale
    font = QtGui.QFont("Segoe UI")
    font.setPixelSize(max(1, int(round(12 * scale))))
    font.setBold(True)
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    painter.setOpacity(1.0)
    painter.setFont(font)
    for u, v, number, severity in pins:
        centre = QtCore.QPointF(left + u * w, top + v * h)
        if number == selected:
            painter.setBrush(Qt.NoBrush)
            for pen_color, width in ((QtGui.QColor(0, 0, 0, 150), 5.0), (QtGui.QColor(MARK_COLOR), 3.0)):
                painter.setPen(QtGui.QPen(pen_color, width * scale))
                painter.drawEllipse(centre, radius + 4.0 * scale, radius + 4.0 * scale)
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 230), 1.5 * scale))
        painter.setBrush(QtGui.QColor(fills.get(severity, fills["medium"])))
        painter.drawEllipse(centre, radius, radius)
        painter.setPen(QtGui.QColor("#101216"))
        painter.drawText(QtCore.QRectF(centre.x() - radius, centre.y() - radius,
                                       2 * radius, 2 * radius), Qt.AlignCenter, str(number))
    painter.setBrush(Qt.NoBrush)


class PinLayer(QtWidgets.QWidget):
    """The pins of a review as a window of their own over the grids: unlike
    the overlay it takes the mouse, but only on the pins themselves. Its mask
    is the discs of the pins, and a masked widget gets mouse events on its
    visible part only (QWidget::setMask), so everywhere else the clicks go
    to the viewport as before."""
    clicked = QtCore.Signal(int)                    # the number of the pin

    def __init__(self, overlay):
        super(PinLayer, self).__init__(overlay)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.PointingHandCursor)
        self._frame = (0.0, 0.0, 1.0, 1.0)
        self.pins = []
        self.selected = None

    def place(self, rect, frame, pins, selected):
        """Lie over the overlay (rect on screen) with its pins."""
        if rect != self.geometry():
            self.setGeometry(rect)
        if (frame, list(pins), selected) == (self._frame, self.pins, self.selected):
            return                                  # called on every tick of the overlay
        self._frame, self.pins, self.selected = frame, list(pins), selected
        left, top, w, h = frame
        reach = int(PIN_RADIUS + 7)                 # the disc and the ring of a selected pin
        region = QtGui.QRegion()
        for u, v, _number, _severity in self.pins:
            region = region.united(QtGui.QRegion(
                int(left + u * w) - reach, int(top + v * h) - reach, 2 * reach, 2 * reach,
                QtGui.QRegion.Ellipse))
        self.setMask(region)
        self.update()

    def pin_at(self, x, y):
        """The number of the pin under a point of this window, or None."""
        left, top, w, h = self._frame
        for u, v, number, _severity in reversed(self.pins):
            if math.hypot(x - (left + u * w), y - (top + v * h)) <= PIN_RADIUS + 3:
                return number
        return None

    def mousePressEvent(self, event):
        number = self.pin_at(event.pos().x(), event.pos().y())
        if number is not None:
            self.clicked.emit(number)
        event.accept()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        try:
            paint_pins(painter, self._frame, self.pins, self.selected)
        except Exception as e:
            print("Composer: drawing failed ({})".format(e))
        finally:
            painter.end()


class CropLayer(QtWidgets.QWidget):
    """The outline of the crop as a window of its own over the grids, so
    that the crop can be dragged about the frame. Like the layer of the pins
    it takes the mouse on its mask only: a band along the outline. The band
    is painted all but transparent, since a translucent window lets the
    mouse through wherever nothing is painted."""
    moved = QtCore.Signal(float, float)             # the new shift of the crop
    BAND = 6                                        # pixels to each side of the outline

    def __init__(self, overlay):
        super(CropLayer, self).__init__(overlay)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.SizeAllCursor)
        self._placed = None
        self._room = (0.0, 0.0)                     # pixels the crop can go each way
        self._shift = (0.0, 0.0)
        self._drag = None                           # (x, y, shift) where a drag began
        self.flip = False                           # the viewport is shown mirrored

    def place(self, rect, frame, crop, shift):
        """Lie over the overlay (rect on screen) with the band on the crop
        (x, y, w, h in frame units) that sits at `shift`."""
        if rect != self.geometry():
            self.setGeometry(rect)
        if (frame, crop, shift) == self._placed:
            return                                  # called on every tick of the overlay
        self._placed = (frame, crop, shift)
        left, top, w, h = frame
        x, y, cw, ch = crop
        self._room = ((1.0 - cw) * w / 2.0, (1.0 - ch) * h / 2.0)
        self._shift = shift
        box = QtCore.QRect(int(round(left + x * w)), int(round(top + y * h)),
                           int(round(cw * w)), int(round(ch * h)))
        band = self.BAND
        self.setMask(QtGui.QRegion(box.adjusted(-band, -band, band, band)).subtracted(
            QtGui.QRegion(box.adjusted(band, band, -band, -band))))
        self.update()

    def begin(self, x, y):
        self._drag = (x, y, self._shift)

    def drag(self, x, y):
        """The mouse went to a point of this window with the button down."""
        if self._drag is None:
            return
        x0, y0, (sx, sy) = self._drag
        if self._room[0] >= 1.0:
            sx += (x0 - x if self.flip else x - x0) / self._room[0]
        if self._room[1] >= 1.0:
            sy += (y - y0) / self._room[1]
        self.moved.emit(*tidy_shift((sx, sy)))

    def end(self):
        self._drag = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.begin(event.pos().x(), event.pos().y())
        event.accept()

    def mouseMoveEvent(self, event):
        self.drag(event.pos().x(), event.pos().y())
        event.accept()

    def mouseReleaseEvent(self, event):
        self.end()
        event.accept()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        try:
            painter.fillRect(self.rect(), QtGui.QColor(0, 0, 0, 1))
        finally:
            painter.end()


# ---------------------------------------------------------------------------
# Custom title bar
# ---------------------------------------------------------------------------
class CustomDockWidgetTitleBar(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super(CustomDockWidgetTitleBar, self).__init__(parent)
        self.setObjectName("titlebar")
        self.setFixedHeight(32)
        self.setAutoFillBackground(True)
        # A plain QWidget subclass ignores stylesheet backgrounds without this.
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._collapsed = False

        self.logo = QtWidgets.QLabel()
        self.logo.setFixedSize(16, 16)
        self.logo.setScaledContents(True)

        self.titleLabel = QtWidgets.QLabel("Composer")
        self.titleLabel.setObjectName("title")
        self.versionLabel = QtWidgets.QLabel(VERSION)
        self.versionLabel.setObjectName("version")

        self.language_button = self._button(self.parentWidget().open_language_menu)
        self.language_button.setObjectName("language")
        self.language_button.setText(LANG.upper())
        self.language_button.setToolTip(tr("Interface language"))
        self.font_button = self._button(self.parentWidget().open_font_menu)
        self.font_button.setObjectName("language")
        self.font_button.setText("Aa")
        self.font_button.setToolTip(tr("Text size"))
        self.theme_button = self._button(self.parentWidget().toggle_theme)
        self.minimize_button = self._button(self.parentWidget().toggle_collapsed)
        self.close_button = self._button(self.parentWidget().close)
        self.close_button.setObjectName("close")
        self.close_button.setToolTip(tr("Close"))

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 4, 0)
        layout.setSpacing(6)
        layout.addWidget(self.logo)
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.versionLabel)
        layout.addStretch()
        layout.addWidget(self.language_button)
        layout.addWidget(self.font_button)
        layout.addWidget(self.theme_button)
        layout.addWidget(self.minimize_button)
        layout.addWidget(self.close_button)

        self.apply_theme()

    def _button(self, slot):
        button = Button()
        button.setCursor(Qt.PointingHandCursor)
        button.setFixedSize(26, 24)
        button.setIconSize(QtCore.QSize(14, 14))
        button.clicked.connect(slot)
        return button

    def apply_theme(self):
        self.setStyleSheet(themed(TITLEBAR_STYLE))
        self.logo.setPixmap(make_icon("grid", T["accent"]).pixmap(64, 64))
        self.close_button.setIcon(make_icon("close", T["text_dim"]))
        # The button shows the theme a click switches to.
        dark = T["window"] == DARK["window"]
        self.theme_button.setIcon(make_icon("sun" if dark else "moon", T["text_dim"]))
        self.theme_button.setToolTip(
            tr("Switch to the light theme") if dark else tr("Switch to the dark theme"))
        self.set_collapsed(self._collapsed)

    def set_collapsed(self, collapsed):
        """Flip the minimize glyph between roll-up and roll-down."""
        self._collapsed = collapsed
        self.minimize_button.setIcon(
            make_icon("plus" if collapsed else "minus", T["text_dim"]))
        self.minimize_button.setToolTip(
            tr("Expand panel") if collapsed else tr("Collapse panel"))


# ---------------------------------------------------------------------------
# The dialog of the API key: which service, the key, the model
# ---------------------------------------------------------------------------
DIALOG_STYLE = """
QDialog { background-color: @window@; }
QLabel { color: @text@; font: 12px "Segoe UI"; background: transparent; }
QLabel#caption { color: @text_faint@; font: 11px "Segoe UI"; }
QLineEdit, QComboBox {
    background-color: @surface@; color: @text@;
    border: 1px solid @border@; border-radius: 6px;
    padding: 4px 8px; min-height: 20px; font: 12px "Segoe UI";
    selection-background-color: @accent@; selection-color: @accent_text@;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid @accent@; }
QComboBox QAbstractItemView {
    background-color: @surface@; color: @text@; border: 1px solid @border@;
    selection-background-color: @select@; selection-color: @text@; outline: none;
}
QPushButton {
    background-color: @button@; color: @text@;
    border: 1px solid @border@; border-radius: 7px;
    padding: 6px 16px; font: 12px "Segoe UI";
}
QPushButton:hover { background-color: @button_hover@; border: 1px solid @text_faint@; }
QPushButton#primary {
    background-color: @accent@; color: @accent_text@; border: 1px solid @accent@;
    font: 600 12px "Segoe UI";
}
QPushButton#primary:hover { background-color: @accent_hover@; }
"""


def line_height(size):
    """Height of a line of the panel's text of that size, px."""
    font = QtGui.QFont("Segoe UI")
    font.setPixelSize(int(size))
    return QtGui.QFontMetrics(font).height()


class Dot(QtWidgets.QWidget):
    """The dot before a hint: as tall as the first line of its text and
    drawn in the middle of it, so it sits on the line at any size of text."""
    SIZE = 8

    def __init__(self, color, height, parent=None):
        super(Dot, self).__init__(parent)
        self._color = QtGui.QColor(color)
        self.setFixedSize(self.SIZE, max(self.SIZE, int(height)))

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        try:
            painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self._color)
            painter.drawEllipse(QtCore.QRectF(0.0, (self.height() - self.SIZE) / 2.0 + 0.5,
                                              self.SIZE, self.SIZE))
        finally:
            painter.end()


class QuietCombo(QtWidgets.QComboBox):
    """A list that the mouse wheel does not change: the panel scrolls, and
    the wheel passing over a list would pick another language or kind of
    review unseen."""

    def wheelEvent(self, event):
        event.ignore()


class RegionCanvas(QtWidgets.QWidget):
    """The picture, with the part to review dragged out on it."""

    def __init__(self, image, region=None, parent=None):
        super(RegionCanvas, self).__init__(parent)
        self._image = image
        self._shown = None                  # the picture at the size it is on show
        self._hint = image.size().scaled(900, 620, Qt.KeepAspectRatio)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)
        self.region = tidy_region(region) if region else None
        self._from = None                   # where the drag began, in shares of the picture

    def sizeHint(self):
        return self._hint

    def minimumSizeHint(self):
        return QtCore.QSize(240, 160)

    def box(self):
        """Where the picture is in this widget: as large as fits, in the
        middle, (left, top, w, h) in pixels."""
        size = self._image.size().scaled(self.size(), Qt.KeepAspectRatio)
        return ((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                max(1, size.width()), max(1, size.height()))

    def _share(self, x, y):
        left, top, w, h = self.box()
        return (min(1.0, max(0.0, (x - left) / float(w))),
                min(1.0, max(0.0, (y - top) / float(h))))

    def begin(self, x, y):
        self._from = self._share(x, y)
        self.region = None
        self.update()

    def drag(self, x, y):
        if self._from is None:
            return
        u, v = self._share(x, y)
        self.region = (min(u, self._from[0]), min(v, self._from[1]),
                       abs(u - self._from[0]), abs(v - self._from[1]))
        self.update()

    def end(self):
        """The drag is over: a part too small to review is no part."""
        self._from = None
        self.region = tidy_region(self.region) if self.region else None
        self.update()

    def mousePressEvent(self, event):
        self.begin(event.pos().x(), event.pos().y())

    def mouseMoveEvent(self, event):
        self.drag(event.pos().x(), event.pos().y())

    def mouseReleaseEvent(self, event):
        self.end()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        try:
            left, top, bw, bh = self.box()
            if self._shown is None or (self._shown.width(), self._shown.height()) != (bw, bh):
                self._shown = self._image.scaled(bw, bh, Qt.IgnoreAspectRatio,
                                                 Qt.SmoothTransformation)
            painter.drawImage(left, top, self._shown)
            if self.region:
                x, y, w, h = self.region
                rect = QtCore.QRectF(left + x * bw, top + y * bh, w * bw, h * bh)
                outer = QtGui.QPainterPath()
                outer.addRect(QtCore.QRectF(left, top, bw, bh))
                inner = QtGui.QPainterPath()
                inner.addRect(rect)
                painter.fillPath(outer.subtracted(inner), QtGui.QColor(0, 0, 0, 140))
                painter.setPen(QtGui.QPen(QtGui.QColor(MARK_COLOR), 1.5))
                painter.drawRect(rect)
        except Exception as e:
            print("Composer: drawing failed ({})".format(e))
        finally:
            painter.end()


class PictureView(QtWidgets.QWidget):
    """A picture as large as fits, in the middle, flipped left to right
    when asked to."""

    def __init__(self, parent=None):
        super(PictureView, self).__init__(parent)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self._image = None
        self._shown = None                  # the picture at the size it is on show
        self.mirrored = True

    def set_image(self, image, mirrored=None):
        if mirrored is not None:
            self.mirrored = bool(mirrored)
        self._image = image
        self._shown = None
        self.updateGeometry()
        self.update()

    def image(self):
        """The picture as it is shown (flipped or not), or None."""
        if self._image is None:
            return None
        return self._image.mirrored(True, False) if self.mirrored else self._image

    def sizeHint(self):
        if self._image is None:
            return QtCore.QSize(640, 400)
        return self._image.size().scaled(900, 620, Qt.KeepAspectRatio)

    def minimumSizeHint(self):
        return QtCore.QSize(240, 160)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        try:
            if self._image is None:
                return
            size = self._image.size().scaled(self.size(), Qt.KeepAspectRatio)
            if self._shown is None or self._shown.size() != size:
                self._shown = self.image().scaled(size, Qt.IgnoreAspectRatio,
                                                  Qt.SmoothTransformation)
            painter.drawImage((self.width() - size.width()) // 2,
                              (self.height() - size.height()) // 2, self._shown)
        except Exception as e:
            print("Composer: drawing failed ({})".format(e))
        finally:
            painter.end()


class MirrorDialog(QtWidgets.QDialog):
    """What was rendered last, flipped left to right: the frame buffer of
    Corona or V-Ray, read again every couple of seconds while this is open."""

    def __init__(self, parent, gamma=GAMMA_DEFAULT):
        super(MirrorDialog, self).__init__(parent)
        self.gamma = gamma                  # the panel's, see set_mirror_gamma
        self.setWindowTitle(tr("Mirrored render"))
        self.setStyleSheet(themed(DIALOG_STYLE))
        self.view = PictureView(self)
        self.caption = QtWidgets.QLabel("")
        self.caption.setObjectName("caption")
        self.flip_btn = Button(tr("Mirror"))
        self.flip_btn.setCheckable(True)
        self.flip_btn.setChecked(True)
        self.flip_btn.setToolTip(tr("Flip the picture left to right, or show it as rendered"))
        self.flip_btn.toggled.connect(lambda on: self.view.set_image(self.view._image, on))
        refresh = Button(tr("Refresh"))
        refresh.clicked.connect(self.refresh)
        close = Button(tr("Close"))
        close.clicked.connect(self.reject)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.flip_btn)
        buttons.addWidget(refresh)
        buttons.addStretch()
        buttons.addWidget(close)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(self.caption)
        layout.addWidget(self.view, 1)
        layout.addLayout(buttons)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)
        self.finished.connect(lambda _result: self._timer.stop())
        self.refresh()
        self._timer.start()

    def refresh(self):
        image, source = frame_buffer_image(self.gamma)
        if image is None:
            self.caption.setText(tr("Nothing has been rendered yet ({}).").format(source))
        else:
            self.caption.setText(tr("Rendered picture: {}, {} x {}").format(
                source, image.width(), image.height()))
        self.view.set_image(image)


class RegionDialog(QtWidgets.QDialog):
    """Picks the part of the picture a review is about."""

    def __init__(self, parent, image, region=None):
        super(RegionDialog, self).__init__(parent)
        self.setWindowTitle(tr("Picture to review"))
        self.setStyleSheet(themed(DIALOG_STYLE))
        self.canvas = RegionCanvas(image, region, self)
        hint = QtWidgets.QLabel(tr("Drag a rectangle over the part to review. "
                                   "The whole picture is still sent, as context."))
        hint.setObjectName("caption")
        whole = Button(tr("Whole picture"))
        whole.clicked.connect(self._whole)
        ok = Button(tr("OK"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        cancel = Button(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(whole)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(hint)
        layout.addWidget(self.canvas, 1)    # a larger window is a larger picture
        layout.addLayout(buttons)

    def _whole(self):
        self.canvas.region = None
        self.canvas.update()

    def region(self):
        return self.canvas.region


class KeyDialog(QtWidgets.QDialog):
    """Asks for the API key of a review service. Pasting a key picks the
    service it looks like; the model field stays empty for the service's own."""

    def __init__(self, parent, provider, key, model):
        super(KeyDialog, self).__init__(parent)
        self.setWindowTitle(tr("AI for render reviews"))
        self.setStyleSheet(themed(DIALOG_STYLE))
        self._chosen = False                # the service was picked by hand

        self.provider_combo = QtWidgets.QComboBox()
        for info in PROVIDERS:
            self.provider_combo.addItem(info[1], info[0])
        self.provider_combo.setCurrentIndex(PROVIDER_IDS.index(provider_info(provider)[0]))
        self.key_edit = QtWidgets.QLineEdit(key)
        self.key_edit.setEchoMode(QtWidgets.QLineEdit.Password)
        self.key_edit.setMinimumWidth(320)
        self.model_edit = QtWidgets.QLineEdit(model)
        hint = QtWidgets.QLabel(tr("Paste the key: the service is recognised by it. "
                                   "Leave the key empty to switch the reviews off."))
        hint.setObjectName("caption")
        hint.setWordWrap(True)

        form = QtWidgets.QFormLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addRow(tr("API key"), self.key_edit)
        form.addRow(tr("Service"), self.provider_combo)
        form.addRow(tr("Model"), self.model_edit)

        ok = Button(tr("OK"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        cancel = Button(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(ok)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addLayout(buttons)

        self.provider_combo.activated.connect(self._provider_picked)
        self.provider_combo.currentIndexChanged.connect(self._show_default_model)
        self.key_edit.textChanged.connect(self._key_changed)
        self._show_default_model()

    def _provider_picked(self, _index):
        self._chosen = True

    def _key_changed(self, text):
        """A pasted key picks its service, unless one was picked by hand."""
        provider = guess_provider(text)
        if provider and not self._chosen:
            self.provider_combo.setCurrentIndex(PROVIDER_IDS.index(provider))

    def _show_default_model(self, _index=0):
        self.model_edit.setPlaceholderText(tr("Leave empty for the default: {}").format(
            provider_info(self.provider())[2]))

    def provider(self):
        return PROVIDER_IDS[max(0, self.provider_combo.currentIndex())]

    def values(self):
        """(key, service, model) as set_key() takes them."""
        return self.key_edit.text().strip(), self.provider(), self.model_edit.text().strip()


# ---------------------------------------------------------------------------
# Main dock widget
# ---------------------------------------------------------------------------
class ComposerDockWidget(QtWidgets.QDockWidget):
    def __init__(self, parent=None):
        super(ComposerDockWidget, self).__init__(parent)
        self.setWindowFlags(Qt.Tool)
        self.setWindowTitle("Composer {}".format(VERSION))
        self.setAttribute(Qt.WA_DeleteOnClose)

        self.state = load_state()
        self.rows = {}                      # grid key -> its widgets
        self.overlay = GridOverlay(parent)
        # "auto" follows the 3ds Max colour scheme; the title bar button
        # switches to an explicit "dark" / "light" and that choice is kept.
        self._theme_mode = load_theme_mode()

        # Roll-up state (Qt::Tool windows have no real minimize -- see toggle_collapsed)
        self._collapsed = False
        self._expanded_size = QtCore.QSize(280, 860)
        self._expanded_pos = None
        self._saved_min_height = 0
        self._saved_max_height = 16777215

        self.hints = []                     # camera hints on show, see camera_hints()
        self.hint_buttons = {}              # fix action -> its button
        self._hint_key = None               # what the hint rows were last built from
        self.object_hints = []              # hints for the selected objects
        self.object_buttons = {}            # ("move", object index, "line" / "point") -> button
        self._object_key = None
        self._objects_note = ""             # shown when there is nothing to hint
        self._moves = {}                    # the same keys -> (node, move), as of the last look
        self.frame_hints = []               # the last check of the whole frame
        self.frame_buttons = {}             # ("select", n) -> button
        self._frame_nodes = []              # the objects of those buttons
        self.review = None                  # the review on show, see parse_review()
        self.review_rows = []
        self._review_path = load_text("review_image")
        self._review_wait = None            # id of the review being waited for
        self._provider, self._key, self._model = load_review_account()
        self._reviews = load_cache()        # review id -> review
        self._reviewer = Reviewer(self)
        self._reviewer.done.connect(self._review_done)
        self._focus = focus_info(load_text("review_kind"))[0]       # what a review is about
        self._note = tidy_note(load_text("review_note"))            # the user's wishes for it
        self._picture = None                # the window of the picture while it is open
        self._mirror_dialog = None          # the window of the mirrored render
        self._steppers = []                 # [(number field, its minus, its plus)]
        self._sections = {}                 # key: (its heading button, [what it folds away])
        self._region = load_region()        # the part of the picture to review, or None
        self._issue = None                  # the number of the issue picked, as on its pin
        self._issue_rows = {}               # number of an issue -> its row in the panel
        self._font_size = load_font_size()                  # of the panel itself
        self._review_font_size = load_review_font_size()    # of the text of a review
        self.overlay.pin_layer.clicked.connect(self._pin_clicked)
        self.overlay.crop_layer.moved.connect(self.set_crop_shift)
        self._camera_timer = QtCore.QTimer(self)
        self._camera_timer.setInterval(CAMERA_POLL_MS)
        self._camera_timer.timeout.connect(self.poll)

        self.initUI()
        self.setTitleBarWidget(CustomDockWidgetTitleBar(self))
        self.apply_theme()
        self._push()
        self.poll()
        self._camera_timer.start()
        self._sync_review()

    # -- UI -----------------------------------------------------------------
    def initUI(self):
        root = QtWidgets.QWidget()
        root.setObjectName("root")
        self._root = root

        main_layout = QtWidgets.QVBoxLayout(root)
        main_layout.setContentsMargins(10, 10, 10, 8)
        main_layout.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        heading = QtWidgets.QLabel(tr("Grids"))
        heading.setObjectName("heading")
        self.off_btn = Button(tr("All off"))
        self.off_btn.setCursor(Qt.PointingHandCursor)
        self.off_btn.setToolTip(tr("Take every grid off the viewport"))
        self.off_btn.clicked.connect(self.all_off)
        head.addWidget(heading)
        head.addStretch()
        head.addWidget(self.off_btn)
        main_layout.addLayout(head)

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        rows = QtWidgets.QVBoxLayout(card)
        rows.setContentsMargins(6, 6, 6, 6)
        rows.setSpacing(2)
        for key, title, _color, variants, tooltip in GRIDS:
            rows.addLayout(self._grid_row(key, tr(title), variants, tr(tooltip)))
            if key == "custom":
                rows.addLayout(self._divs_row())
            elif key == "crop":
                rows.addLayout(self._crop_size_row())
        rows.addLayout(self._mirror_row())
        main_layout.addWidget(card)

        self.opacity_slider = self._slider(20, 100, self.state["opacity"], self.set_opacity)
        self.width_slider = self._slider(1, 4, self.state["width"], self.set_width)
        form = QtWidgets.QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        for line, (text, slider) in enumerate(((tr("Opacity"), self.opacity_slider),
                                               (tr("Line"), self.width_slider))):
            label = QtWidgets.QLabel(text)
            label.setObjectName("caption")
            form.addWidget(label, line, 0)
            form.addWidget(slider, line, 1)
        main_layout.addLayout(form)

        # --- Camera hints ---
        head = QtWidgets.QHBoxLayout()
        heading = QtWidgets.QLabel(tr("Camera"))
        heading.setObjectName("heading")
        self.camera_label = QtWidgets.QLabel("")
        self.camera_label.setObjectName("caption")
        head.addWidget(heading)
        head.addStretch()
        head.addWidget(self.camera_label)
        main_layout.addSpacing(4)
        main_layout.addLayout(head)

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        self.hints_layout = QtWidgets.QVBoxLayout(card)
        self.hints_layout.setContentsMargins(10, 8, 10, 8)
        self.hints_layout.setSpacing(8)
        main_layout.addWidget(card)
        main_layout.addLayout(self._flip_row())

        # --- Hints for the selected objects ---
        heading = QtWidgets.QLabel(tr("Selected objects"))
        heading.setObjectName("heading")
        main_layout.addSpacing(4)
        main_layout.addWidget(heading)

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        self.objects_layout = QtWidgets.QVBoxLayout(card)
        self.objects_layout.setContentsMargins(10, 8, 10, 8)
        self.objects_layout.setSpacing(8)
        main_layout.addWidget(card)

        # --- The frame as a whole: on demand, it walks the scene ---
        head = QtWidgets.QHBoxLayout()
        heading = self._section_button("frame", tr("Whole frame"))
        self.frame_btn = self._mini_button(
            tr("Check"), self.check_frame,
            tr("Look through the scene for objects the frame cuts or touches,\n"
               "and at how they weigh left against right"))
        head.addWidget(heading)
        head.addStretch()
        head.addWidget(self.frame_btn)
        main_layout.addSpacing(4)
        main_layout.addLayout(head)

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        self.frame_layout = QtWidgets.QVBoxLayout(card)
        self.frame_layout.setContentsMargins(10, 8, 10, 8)
        self.frame_layout.setSpacing(8)
        main_layout.addWidget(card)
        self._sections["frame"][1].extend([self.frame_btn, card])

        # --- Review of a finished render (needs the user's own API key) ---
        head = QtWidgets.QHBoxLayout()
        heading = self._section_button("review", tr("Render review"))
        self.key_btn = self._mini_button(tr("API key…"), self.ask_key)
        self.save_btn = self._mini_button(
            tr("Save…"), self.save_review,
            tr("Save this review as a text file, with the picture and its pins next to it"))
        # The buttons of the heading and the body of the block are each in a
        # widget of their own: folding the block hides those two, whatever the
        # block shows or hides inside them (see _sync_review).
        head_buttons = QtWidgets.QWidget()
        buttons = QtWidgets.QHBoxLayout(head_buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        buttons.addWidget(self.save_btn)
        buttons.addWidget(self.key_btn)
        head.addWidget(heading)
        head.addStretch()
        head.addWidget(head_buttons)
        main_layout.addSpacing(4)
        main_layout.addLayout(head)
        review_body = QtWidgets.QWidget()
        body_layout = QtWidgets.QVBoxLayout(review_body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(8)
        self._sections["review"][1].extend([head_buttons, review_body])

        self.review_tools = QtWidgets.QWidget()
        tools = QtWidgets.QGridLayout(self.review_tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setHorizontalSpacing(6)
        tools.setVerticalSpacing(6)
        self.image_label = QtWidgets.QLabel("")
        self.image_label.setObjectName("caption")
        self.image_btn = self._mini_button(
            tr("Choose…"), self.choose_render, tr("Pick the rendered picture to review"))
        self.review_btn = self._mini_button(
            tr("Review"), self.start_review,
            tr("Send this picture to the AI service for a review of its composition.\n"
               "It is billed to your API key; a review already made is shown again for free."))
        self.language_combo = QuietCombo()
        for index, language in enumerate(LANGUAGES):
            self.language_combo.addItem(LANGUAGE_CODES[language], language)
            self.language_combo.setItemData(index, language, Qt.ToolTipRole)
        self.language_combo.setCurrentIndex(LANGUAGES.index(load_language()))
        self.language_combo.setToolTip(tr("Language of the review"))
        self.language_combo.currentIndexChanged.connect(self._language_changed)
        self.pins_btn = self._mini_button(
            tr("Pins"), None,
            tr("Show the issues of the review as numbered pins over the viewport"))
        self.pins_btn.setCheckable(True)
        self.pins_btn.setChecked(load_text("review_pins") != "off")
        self.pins_btn.toggled.connect(self._pins_toggled)
        tools.addWidget(self.image_label, 0, 0, 1, 2)
        tools.addWidget(self.image_btn, 0, 2)
        tools.addWidget(self.review_btn, 1, 0)
        tools.addWidget(self.language_combo, 1, 1)
        tools.addWidget(self.pins_btn, 1, 2)
        self.focus_combo = QuietCombo()
        for focus in FOCUSES:
            self.focus_combo.addItem(tr(focus[1]), focus[0])
        self.focus_combo.setCurrentIndex(FOCUS_KEYS.index(self._focus))
        self.focus_combo.setToolTip(tr("What the review is about"))
        self.focus_combo.currentIndexChanged.connect(self._focus_changed)
        self.area_btn = self._mini_button(
            tr("Picture…"), self.choose_region,
            tr("Look at the picture. Drag a frame on it to review only that part."))
        self.area_btn.setCheckable(True)
        tools.addWidget(self.focus_combo, 2, 0, 1, 2)
        tools.addWidget(self.area_btn, 2, 2)
        self.note_edit = QtWidgets.QPlainTextEdit()
        self.note_edit.setPlainText(self._note)
        self.note_edit.setPlaceholderText(
            tr("What to look at and what to leave alone (optional)"))
        self.note_edit.setToolTip(
            tr("Your own wishes for the review, sent with the picture.\n"
               "A review asked for with other wishes is a review of its own."))
        self.note_edit.setTabChangesFocus(True)
        self.note_edit.setFixedHeight(64)
        self.note_edit.textChanged.connect(self._note_changed)
        self._note_timer = QtCore.QTimer(self)      # typing: the panel follows once it stops
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(500)
        self._note_timer.timeout.connect(self._sync_review)
        tools.addWidget(self.note_edit, 3, 0, 1, 3)
        tools.setColumnStretch(1, 1)
        body_layout.addWidget(self.review_tools)

        card = QtWidgets.QFrame()
        card.setObjectName("card")
        self.review_card = card
        # Every row of a review has a margin of its own (6, 4, 6, 4), which is
        # what lights up when its issue is picked: with these the text stands
        # where it does in the cards above.
        self.review_layout = QtWidgets.QVBoxLayout(card)
        self.review_layout.setContentsMargins(4, 4, 4, 4)
        self.review_layout.setSpacing(0)
        body_layout.addWidget(card)
        main_layout.addWidget(review_body)
        for key in self._sections:          # folded until asked for: the panel stays short
            self.set_section(key, load_text("section_" + key) == "open", remember=False)

        main_layout.addStretch()
        self.status_label = QtWidgets.QLabel("")
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)

        # The panel is taller than many screens once a review is in: it scrolls.
        scroll = QtWidgets.QScrollArea()
        scroll.setObjectName("scroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(root)
        self._scroll = scroll
        self.setWidget(scroll)
        # The widest row (the mirror and its gamma) and the scroll bar beside it.
        self.setMinimumSize(310, 420)
        self.resize(300, 860)

    def _section_button(self, key, title):
        """The heading of a block that folds away: a click shows or hides the
        block under it. What it hides is added to self._sections[key][1]."""
        button = Button(title)
        button.setObjectName("section")
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        button.setIconSize(QtCore.QSize(14, 14))
        button.setToolTip(tr("Show or hide this block"))
        button.clicked.connect(lambda _=False, k=key: self.set_section(k, not self.section_open(k)))
        self._sections[key] = (button, [])
        return button

    def section_open(self, key):
        return bool(self._sections[key][0].property("open"))

    def set_section(self, key, on, remember=True):
        """Unfold or fold a block of the panel; folded is how it starts."""
        button, parts = self._sections[key]
        button.setProperty("open", bool(on))
        button.setIcon(make_icon("chevron_down" if on else "chevron_right", T["text_dim"]))
        for part in parts:
            part.setVisible(bool(on))
        if remember:
            save_text("section_" + key, "open" if on else "")

    def _mini_button(self, text, slot, tooltip=""):
        button = Button(text)
        button.setObjectName("mini")
        button.setCursor(Qt.PointingHandCursor)
        if tooltip:
            button.setToolTip(tooltip)
        if slot is not None:
            button.clicked.connect(slot)
        return button

    def _grid_row(self, key, title, variants, tooltip):
        grid = self.state["grids"][key]
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)

        swatch = Button()
        swatch.setFixedSize(18, 18)
        swatch.setCursor(Qt.PointingHandCursor)
        swatch.setToolTip(tr("Colour of the lines"))
        swatch.clicked.connect(lambda _=False, k=key: self.pick_color(k))

        toggle = Button(title)
        toggle.setObjectName("row")
        toggle.setCheckable(True)
        toggle.setChecked(grid["on"])
        toggle.setCursor(Qt.PointingHandCursor)
        toggle.setToolTip(tooltip)
        toggle.toggled.connect(lambda on, k=key: self.set_grid(k, on))

        row.addWidget(swatch)
        row.addWidget(toggle, 1)
        widgets = {"swatch": swatch, "toggle": toggle, "flip": None}
        if variants > 1:
            flip = Button()
            flip.setObjectName("flat")
            flip.setCursor(Qt.PointingHandCursor)
            flip.setIconSize(QtCore.QSize(16, 16))
            flip.setToolTip(tr("Flip"))
            flip.clicked.connect(lambda _=False, k=key: self.next_variant(k))
            row.addWidget(flip)
            widgets["flip"] = flip
        if key == "crop":
            self.crop_combo = QtWidgets.QComboBox()
            self.crop_combo.addItems([name for name, _ratio in CROPS])
            self.crop_combo.setCurrentText(self.state["crop"])
            self.crop_combo.setToolTip(tr("Format the frame is cropped to"))
            self.crop_combo.currentTextChanged.connect(self.set_crop)
            row.addWidget(self.crop_combo)
        self.rows[key] = widgets
        return row

    def _divs_row(self):
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 4)
        row.setSpacing(6)
        self.div_spins = []
        for axis, text in enumerate(("X", "Y")):
            label = QtWidgets.QLabel(text)
            label.setObjectName("caption")
            spin = QtWidgets.QSpinBox()
            spin.setRange(0, 99)
            spin.setValue(self.state["divs"][axis])
            spin.setToolTip(tr("Lines across the width") if axis == 0
                            else tr("Lines across the height"))
            spin.valueChanged.connect(lambda _value, s=self: s._divs_changed())
            row.addWidget(label)
            row.addWidget(self._stepper(spin), 1)
            self.div_spins.append(spin)
        return row

    def _stepper(self, spin):
        """A number field with the panel's own minus and plus buttons next to
        it, in place of the arrows Qt draws: returns the three as one widget."""
        spin.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        spin.setAlignment(Qt.AlignCenter)
        box = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(spin, 1)
        buttons = []
        for step in (spin.stepDown, spin.stepUp):
            button = Button()
            button.setObjectName("step")
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.NoFocus)
            button.setAutoRepeat(True)
            button.setIconSize(QtCore.QSize(12, 12))
            button.clicked.connect(step)
            layout.addWidget(button)
            buttons.append(button)
        self._steppers.append((spin, buttons[0], buttons[1]))   # themed in apply_theme
        return box

    def _flip_row(self):
        """Under the camera hints: move the camera to the other side of an
        axis, to look at the same point from there at the same angle."""
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        label = QtWidgets.QLabel(tr("Flip"))
        label.setObjectName("caption")
        label.setToolTip(tr("Move the camera to the other side of an axis: it looks at the\n"
                            "same point from there at the same angle. One undo step."))
        row.addWidget(label)
        self.flip_buttons = {}
        tips = {"x": tr("Across the X axis: the camera crosses to the other side of it"),
                "y": tr("Across the Y axis: the camera crosses to the other side of it"),
                "z": tr("Half way round the upright Z axis")}
        for axis in FLIP_AXES:
            button = self._mini_button(axis.upper(), lambda _=False, a=axis: self.flip_camera(a),
                                       tips[axis])
            button.setFixedWidth(30)
            row.addWidget(button)
            self.flip_buttons[axis] = button
        row.addStretch()
        self.flip_pivot_combo = QuietCombo()
        self.flip_pivot_combo.addItem(tr("Camera pivot"), "camera")
        self.flip_pivot_combo.addItem(tr("Selected object"), "object")
        if load_text("flip_pivot") == "object":
            self.flip_pivot_combo.setCurrentIndex(1)
        self.flip_pivot_combo.setToolTip(tr("Where the axis goes through"))
        self.flip_pivot_combo.currentIndexChanged.connect(
            lambda _i: save_text("flip_pivot", self.flip_pivot_combo.currentData()))
        row.addWidget(self.flip_pivot_combo)
        return row

    def flip_camera(self, axis):
        """An X / Y / Z button: the selected camera (else the one of the
        viewport) to the other side of that axis, through its own pivot or
        through the pivot of the selected object."""
        try:
            cam = chosen_camera()
            if cam is None:
                self.set_status(tr("Select a camera or look through one to flip it"), warn=True)
                return
            if self.flip_pivot_combo.currentData() == "object":
                around = subjects()
                if not around:
                    self.set_status(tr("Select the object to flip the camera around"), warn=True)
                    return
                pivot = _vec(around[0].pos)
            else:
                pivot = camera_aim_point(cam)
                if pivot is None:
                    self.set_status(tr("This camera has no target to flip around"), warn=True)
                    return
            flip_camera(cam, axis, pivot)
            self.set_status(tr("{} flipped across {}. Ctrl+Z takes it back").format(
                cam.name, axis.upper()))
        except Exception as e:
            self.set_status(tr("Could not flip the camera: {}").format(e), warn=True)
        self.poll_camera()

    def _mirror_row(self):
        """Under the grids: the shot flipped left to right, to see it afresh."""
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(4, 6, 0, 4)
        row.setSpacing(6)
        label = QtWidgets.QLabel()          # the flip icon, painted in apply_theme
        label.setFixedSize(16, 16)
        label.setScaledContents(True)
        label.setToolTip(tr("Mirror"))
        self.mirror_icon = label
        self.mirror_btn = self._mini_button(
            tr("Viewport"), None,
            tr("Show the viewport flipped left to right, with the grids.\n"
               "It is a picture for looking: the mouse still works in the real view."))
        self.mirror_btn.setCheckable(True)
        self.mirror_btn.toggled.connect(self.set_mirror)
        self.mirror_render_btn = self._mini_button(
            tr("Render…"), self.show_render_mirror,
            tr("Show the rendered picture flipped left to right:\n"
               "the frame buffer of Corona or V-Ray, else the last render of 3ds Max"))
        # The gamma of the mirrored viewport, on the same row.
        gamma_tip = tr("Gamma of the mirrored viewport and render: 3ds Max hands their\n"
                       "pictures out without the display gamma. 2.2 matches the usual setting.")
        gamma_label = QtWidgets.QLabel(u"γ")
        gamma_label.setObjectName("caption")
        gamma_label.setToolTip(gamma_tip)
        self.gamma_spin = QtWidgets.QDoubleSpinBox()
        self.gamma_spin.setRange(*GAMMA_RANGE)
        self.gamma_spin.setSingleStep(0.1)
        self.gamma_spin.setDecimals(1)
        self.gamma_spin.setValue(tidy_gamma(load_text("mirror_gamma") or GAMMA_DEFAULT))
        self._size_gamma_field()
        self.gamma_spin.setToolTip(gamma_tip)
        self.gamma_spin.valueChanged.connect(self.set_mirror_gamma)
        self.overlay.mirror_gamma = self.gamma_spin.value()
        row.addWidget(label)
        row.addWidget(self.mirror_btn)
        row.addWidget(self.mirror_render_btn)
        row.addStretch()
        row.addWidget(gamma_label)
        row.addWidget(self._stepper(self.gamma_spin))
        return row

    def _size_gamma_field(self):
        """As wide as its number at the size of text in use, with the padding
        and the border of the stylesheet (6 + 6 + 1 + 1) and a little air."""
        font = QtGui.QFont("Segoe UI")
        font.setPixelSize(self._font_size)
        metrics = QtGui.QFontMetrics(font)
        widest = max(metrics.boundingRect(text).width() for text in ("8,8", "8.8"))
        self.gamma_spin.setFixedWidth(widest + 20)

    def set_mirror_gamma(self, value):
        gamma = tidy_gamma(value)
        if abs(self.gamma_spin.value() - gamma) > 0.001:
            self.gamma_spin.setValue(gamma)             # comes back here through valueChanged
            return
        self.overlay.mirror_gamma = gamma
        save_text("mirror_gamma", str(gamma))
        if self.overlay.mirror:
            self.overlay.grab_mirror()
        if self._mirror_dialog is not None:
            self._mirror_dialog.gamma = gamma
            self._mirror_dialog.refresh()

    def set_mirror(self, on):
        """The Mirror viewport button. Not remembered: a session starts with
        the viewport as it is."""
        if self.mirror_btn.isChecked() != bool(on):
            self.mirror_btn.setChecked(bool(on))        # comes back here through toggled
            return
        if on:
            show_safe_frame()
        self.overlay.set_mirror(on)
        self.set_status(tr("The viewport is shown mirrored") if on
                        else tr("The viewport is shown as it is"))

    def show_render_mirror(self):
        """The Mirror render button: the frame buffer flipped, in a window
        that stays open next to the panel."""
        if self._mirror_dialog is not None:
            self._mirror_dialog.raise_()
            self._mirror_dialog.activateWindow()
            self._mirror_dialog.refresh()
            return
        dialog = MirrorDialog(self, self.overlay.mirror_gamma)
        dialog.setModal(False)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        dialog.finished.connect(lambda _result: setattr(self, "_mirror_dialog", None))
        self._mirror_dialog = dialog
        dialog.show()

    def _crop_size_row(self):
        """Under the crop: how large it is. Making it smaller shows how the
        shot would look cropped in (or with the camera moved closer)."""
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 4)
        row.setSpacing(6)
        label = QtWidgets.QLabel(tr("Size"))
        label.setObjectName("caption")
        self.crop_slider = self._slider(CROP_MIN, 100, self.state["crop_scale"],
                                        self.set_crop_scale)
        self.crop_slider.setToolTip(
            tr("Size of the crop: make it smaller to see how the shot could be cropped in"))
        self.crop_size_label = QtWidgets.QLabel("{}%".format(self.state["crop_scale"]))
        self.crop_size_label.setObjectName("caption")
        self.crop_size_label.setMinimumWidth(34)
        self.crop_size_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.crop_centre_btn = self._mini_button(
            tr("Centre"), lambda: self.set_crop_shift(0.0, 0.0),
            tr("Put the crop back in the middle of the frame.\n"
               "To move it, drag its outline on the viewport."))
        row.addWidget(label)
        row.addWidget(self.crop_slider, 1)
        row.addWidget(self.crop_size_label)
        row.addWidget(self.crop_centre_btn)
        return row

    # -- Interface language -------------------------------------------------
    def open_language_menu(self):
        """Title bar button: the languages of the panel."""
        menu = QtWidgets.QMenu(self)
        menu.setStyleSheet(themed(MENU_STYLE))
        for code, name in UI_LANGUAGES:
            action = menu.addAction(code.upper())
            action.setToolTip(name)
            action.setCheckable(True)
            action.setChecked(code == LANG)
            action.triggered.connect(lambda _=False, c=code: self.set_ui_language(c))
        self._language_menu = menu          # kept: a menu without an owner is collected
        button = self.titleBarWidget().language_button
        menu.popup(button.mapToGlobal(QtCore.QPoint(0, button.height())))

    def set_ui_language(self, code):
        """Switch the language of the panel: every text is made when the
        panel is built, so the panel is opened anew where it stands."""
        if code == LANG or code not in dict(UI_LANGUAGES):
            return
        save_text("ui_language", code)
        QtCore.QTimer.singleShot(0, main)

    def _slider(self, low, high, value, slot):
        slider = QtWidgets.QSlider(Qt.Horizontal)
        slider.setRange(low, high)
        slider.setValue(value)
        slider.valueChanged.connect(slot)
        return slider

    def apply_theme(self):
        """Pick the palette (the user's choice, else the one matching the
        3ds Max UI) and restyle everything."""
        if self._theme_mode in ("dark", "light"):
            dark = self._theme_mode == "dark"
        else:
            dark = max_is_dark()
        T.clear()
        T.update(DARK if dark else LIGHT)
        self.setStyleSheet(themed("QDockWidget { background-color: @window@; }"))
        self._scroll.setStyleSheet(sized(themed(STYLESHEET), self._font_size))
        # The text of a review has a size of its own (the nearer sheet wins).
        self.review_card.setStyleSheet(
            'QLabel {{ font: {}px "Segoe UI"; }} QLabel#caption {{ font: {}px "Segoe UI"; }}'.format(
                self._review_font_size, self._font_size - 1))
        self.note_edit.setFixedHeight(3 * line_height(self._font_size) + 14)   # three lines
        # The buttons that share a row with a list are as tall as the list: a
        # line of text, the padding and the border of the stylesheet.
        height = max(18, line_height(self._font_size)) + 8
        for control in (self.review_btn, self.pins_btn, self.area_btn,
                        self.language_combo, self.focus_combo, self.flip_pivot_combo,
                        *self.flip_buttons.values(),
                        self.mirror_btn, self.mirror_render_btn):
            control.setFixedHeight(height)
        self._size_gamma_field()
        for key, (button, _parts) in self._sections.items():
            button.setIcon(make_icon("chevron_down" if self.section_open(key) else "chevron_right",
                                     T["text_dim"]))
        self.mirror_icon.setPixmap(make_icon("flip", T["text_faint"]).pixmap(64, 64))
        for spin, minus, plus in self._steppers:
            minus.setIcon(make_icon("minus", T["text_dim"]))
            plus.setIcon(make_icon("plus", T["text_dim"]))
            for control in (spin, minus, plus):
                control.setFixedHeight(height)
        for key in GRID_KEYS:
            self._paint_swatch(key)
            flip = self.rows[key]["flip"]
            if flip is not None:
                flip.setIcon(make_icon("flip", T["text_dim"]))
        title_bar = self.titleBarWidget()
        if title_bar is not None:
            title_bar.apply_theme()
        self._hint_key = None               # the dots of the hints are themed too
        self._object_key = None
        self.poll()
        self._fill_frame()
        self._fill_review()

    def _paint_swatch(self, key):
        self.rows[key]["swatch"].setStyleSheet(
            "QPushButton {{ background-color: {}; border: 1px solid {}; border-radius: 4px;"
            " padding: 0; min-width: 0; }}".format(self.state["grids"][key]["color"], T["border"]))

    def toggle_theme(self):
        """Title bar button: switch between the dark and the light palette."""
        dark_now = T["window"] == DARK["window"]
        self._theme_mode = "light" if dark_now else "dark"
        save_theme_mode(self._theme_mode)
        self.apply_theme()

    def showEvent(self, event):
        super(ComposerDockWidget, self).showEvent(event)
        round_window_corners(self)

    def toggle_collapsed(self):
        """Roll the panel up into its title bar and back.

        A floating QDockWidget is a Qt::Tool window, which has no real minimize
        button, so collapsing to the title bar is the workable equivalent.
        """
        body = self.widget()
        if body is None:
            return
        title_bar = self.titleBarWidget()
        bar_height = title_bar.height() if title_bar is not None else 32

        if self._collapsed:
            body.show()
            self.setMinimumHeight(self._saved_min_height)
            self.setMaximumHeight(self._saved_max_height)
            self.resize(self._expanded_size)
            if self._expanded_pos is not None:
                self.move(self._expanded_pos)
            self._collapsed = False
        else:
            self._expanded_size = self.size()
            self._expanded_pos = self.pos()
            self._saved_min_height = self.minimumHeight()
            self._saved_max_height = self.maximumHeight()
            body.hide()
            # Fixing both bounds forces the window to shrink to the bar itself.
            self.setMinimumHeight(bar_height)
            self.setMaximumHeight(bar_height)
            self.resize(self.width(), bar_height)
            self._snap_to_main_bottom()
            self._collapsed = True

        if title_bar is not None:
            title_bar.set_collapsed(self._collapsed)

    def _snap_to_main_bottom(self):
        """Park the collapsed bar on the bottom edge of the Max main window."""
        main_win = self.parentWidget()
        if main_win is None:
            return
        area = main_win.frameGeometry()
        frame = self.frameGeometry()
        y = area.bottom() - frame.height() + 1
        right_limit = max(area.left(), area.right() - frame.width() + 1)
        x = min(max(self.x(), area.left()), right_limit)
        self.move(x, y)

    # -- Grids --------------------------------------------------------------
    def set_grid(self, key, on):
        """Put a grid on the viewport or take it off."""
        self.state["grids"][key]["on"] = bool(on)
        toggle = self.rows[key]["toggle"]
        if toggle.isChecked() != bool(on):
            toggle.blockSignals(True)
            toggle.setChecked(bool(on))
            toggle.blockSignals(False)
        self._push()

    def all_off(self):
        for key in GRID_KEYS:
            self.set_grid(key, False)
        self.set_mirror(False)

    def next_variant(self, key):
        """Flip button of a grid: the next of its orientations."""
        count = dict((g[0], g[3]) for g in GRIDS)[key]
        grid = self.state["grids"][key]
        grid["variant"] = (grid["variant"] + 1) % count
        self._push()

    def set_color(self, key, color):
        self.state["grids"][key]["color"] = QtGui.QColor(color).name()
        self._paint_swatch(key)
        self._push()

    def pick_color(self, key):
        title = dict((g[0], g[1]) for g in GRIDS)[key]
        color = QtWidgets.QColorDialog.getColor(
            QtGui.QColor(self.state["grids"][key]["color"]), self, tr(title))
        if color.isValid():
            self.set_color(key, color)

    def _divs_changed(self):
        self.state["divs"] = [spin.value() for spin in self.div_spins]
        self._push()

    def set_divs(self, x, y):
        self.div_spins[0].setValue(int(x))
        self.div_spins[1].setValue(int(y))

    def set_crop(self, name):
        if name in dict(CROPS):
            self.state["crop"] = name
            if self.crop_combo.currentText() != name:
                self.crop_combo.setCurrentText(name)
            self._push()

    def set_crop_scale(self, value):
        """Size of the crop, in percent of the largest one that fits."""
        value = min(100, max(CROP_MIN, int(value)))
        self.state["crop_scale"] = value
        self.crop_size_label.setText("{}%".format(value))
        if self.crop_slider.value() != value:
            self.crop_slider.setValue(value)
        self._push()

    def set_crop_shift(self, across, down):
        """Where the crop sits in the frame (see tidy_shift): dragged by its
        outline on the viewport, put back by the Centre button."""
        shift = list(tidy_shift((across, down)))
        if shift != self.state["crop_shift"]:
            self.state["crop_shift"] = shift
            self._push()

    def set_opacity(self, value):
        self.state["opacity"] = int(value)
        self._push()

    def set_width(self, value):
        self.state["width"] = int(value)
        self._push()

    def _push(self):
        """Hand the state to the overlay and remember it."""
        overlay = self.overlay
        overlay.opacity = self.state["opacity"] / 100.0
        overlay.line_width = float(self.state["width"])
        overlay.divs = tuple(self.state["divs"])
        overlay.crop = dict(CROPS)[self.state["crop"]]
        overlay.crop_scale = self.state["crop_scale"] / 100.0
        overlay.crop_shift = tuple(self.state["crop_shift"])
        items = [(key, self.state["grids"][key]["color"], self.state["grids"][key]["variant"])
                 for key in GRID_KEYS if self.state["grids"][key]["on"]]
        if items:
            show_safe_frame()
        overlay.set_items(items)
        save_state(self.state)
        if items:
            if LANG == "en":                # the one text that needs a plural
                self.set_status("{} on the viewport".format(
                    "1 grid" if len(items) == 1 else "{} grids".format(len(items))))
            else:
                self.set_status(tr("Grids on the viewport: {}").format(len(items)))
        else:
            self.set_status(tr("Pick a grid to draw it over the viewport"))
        self.poll_objects()                 # other grids, other lines to put things on

    def set_status(self, text, warn=False):
        self.status_label.setStyleSheet(
            "color: {};".format(T["warn"] if warn else T["text_faint"]))
        self.status_label.setText(text)

    # -- Camera hints -------------------------------------------------------
    def poll_camera(self):
        """Look at the camera of the viewport again; the rows are only
        rebuilt when what they say has changed."""
        try:
            cam = view_camera()
            info = read_camera(cam) if cam is not None else None
        except Exception as e:              # e.g. the camera was deleted meanwhile
            print("Composer: could not read the camera ({})".format(e))
            info = None
        hints = camera_hints(info) if info else []
        name = info["name"] if info else ""
        key = (name, tuple((h["key"], h["level"], h["text"]) for h in hints))
        if key == self._hint_key:
            return
        self._hint_key = key
        self.hints = hints
        self.camera_label.setText(name)
        self.hint_buttons = self._fill_rows(
            self.hints_layout, hints, tr("Look through a camera to get hints for it"))

    def poll(self):
        self.poll_camera()
        self.poll_objects()

    def _look_at_objects(self):
        """(hints, marks for the viewport, moves of the fix buttons, note
        for when there are no hints) for what is selected now."""
        grids = self.state["grids"]
        lines, points = [], []
        view = read_view()
        if view is not None:
            for key in GRID_KEYS:
                if grids[key]["on"]:
                    xs, pts = grid_targets(key, view["aspect"], grids[key]["variant"],
                                           self.state["divs"])
                    lines += xs
                    points += pts
        if not lines and not points and not any(grids[key]["on"] for key in GRID_KEYS):
            return [], [], {}, tr("Turn a grid on to see where things belong on it")
        if view is None:
            return [], [], {}, tr("Make the camera view the active one to place objects")
        if not lines and not points:
            return [], [], {}, tr("This grid has no lines or points to put things on")
        nodes = subjects()
        if not nodes:
            return [], [], {}, tr("Select an object to see where it sits on the grid")
        if len(nodes) > MAX_SUBJECTS:
            return [], [], {}, tr("Select up to {} objects").format(MAX_SUBJECTS)
        hints, marks, moves = [], [], {}
        for index, node in enumerate(nodes):
            corners = world_corners(node)
            anchor = tuple(sum(c[i] for c in corners) / 8.0 for i in range(3))
            place = placement(view, corners, anchor, lines, points)
            name = str(node.name)
            if place is None:
                hints.append({"key": "object{}".format(index), "level": "info", "fixes": [],
                              "text": tr("{} is behind the camera").format(name)})
                continue
            hints.append(object_hint(index, name, view, place, format_length))
            u, v = place["centre"]
            for kind in ("line", "point"):
                found = place[kind]
                if found is None or found[1] is None or is_still(found[1]):
                    continue
                moves[("move", index, kind)] = (node, found[1])
                marks.append((u, v, found[0], v) if kind == "line"
                             else (u, v, found[0][0], found[0][1]))
        return hints, marks, moves, ""

    def poll_objects(self):
        """Look at the selection again; like the camera rows, these are only
        rebuilt when what they say has changed."""
        try:
            hints, marks, moves, note = self._look_at_objects()
        except Exception as e:              # e.g. an object was deleted meanwhile
            print("Composer: could not read the selection ({})".format(e))
            hints, marks, moves = [], [], {}
            note = tr("Select an object to see where it sits on the grid")
        self._moves = moves
        self.overlay.set_marks(marks)
        key = (note, tuple((h["key"], h["level"], h["text"]) for h in hints))
        if key == self._object_key:
            return
        self._object_key = key
        self._objects_note = note
        self.object_hints = hints
        self.object_buttons = self._fill_rows(self.objects_layout, hints, note)

    def _fill_rows(self, layout, hints, empty_text, review=False):
        """Put hint rows into a card; returns {fix action: its button}. The
        rows of a review are set in by a margin each and have their own size
        of text."""
        inset = (6, 4, 6, 4) if review else (0, 0, 0, 0)
        first_line = line_height(self._review_font_size if review else self._font_size)
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        registry = {}
        if not hints:
            empty = QtWidgets.QLabel(empty_text)
            empty.setObjectName("caption")
            empty.setWordWrap(True)
            empty.setContentsMargins(*inset)
            layout.addWidget(empty)
            return registry
        colors = {"ok": T["ok"], "warn": T["warn"], "info": T["text_faint"], "bad": T["danger"]}
        for hint in hints:
            row = QtWidgets.QWidget()
            grid = QtWidgets.QGridLayout(row)
            grid.setContentsMargins(*inset)
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(4)
            dot = Dot(colors[hint["level"]], first_line)
            text = QtWidgets.QLabel(hint["text"])
            text.setWordWrap(True)
            grid.addWidget(dot, 0, 0, Qt.AlignTop)
            grid.addWidget(text, 0, 1)
            grid.setColumnStretch(1, 1)
            if hint.get("pin"):             # an issue of a review: a click picks its pin
                number = hint["pin"]
                row.setObjectName("issue")
                row.setAttribute(Qt.WA_StyledBackground, True)
                row.setCursor(Qt.PointingHandCursor)
                row.setToolTip(tr("Click to show this issue on the viewport"))
                row.mousePressEvent = lambda _event, n=number: self.select_issue(n)
                self._issue_rows[number] = row
            if hint["fixes"]:
                buttons = QtWidgets.QHBoxLayout()
                buttons.setSpacing(6)
                for label, action in hint["fixes"]:
                    button = Button(tr(label))
                    button.setObjectName("mini")
                    button.setCursor(Qt.PointingHandCursor)
                    if action in FIX_LABELS:
                        tip = tr("{} (Ctrl+Z takes it back)").format(
                            tr(FIX_LABELS[action]).capitalize())
                    elif action[0] == "select":
                        tip = tr("Select this object in the scene")
                    else:
                        tip = tr("Move it along the floor (Ctrl+Z takes it back)")
                    button.setToolTip(tip)
                    button.clicked.connect(lambda _=False, a=action: self.fix(a))
                    buttons.addWidget(button)
                    registry[action] = button
                buttons.addStretch()
                grid.addLayout(buttons, 1, 1)
            layout.addWidget(row)
        return registry

    def move_object(self, action):
        """A "To line" / "To point" button: the move is the one worked out
        at the last look, so it is what the hint says."""
        found = self._moves.get(action)
        try:
            if found is None or not rt.isValidNode(found[0]):
                self.set_status(tr("Nothing to move here"), warn=True)
            else:
                move_node(found[0], found[1])
                self.set_status(tr("Moved {}. Ctrl+Z takes it back").format(found[0].name))
        except Exception as e:
            self.set_status(tr("Could not move it: {}").format(e), warn=True)
        self.poll()

    def fix(self, action):
        """A fix button of a hint."""
        if not isinstance(action, str):
            if action[0] == "select":
                self.select_found(action[1])
            else:
                self.move_object(action)
            return
        try:
            cam = view_camera()
            if cam is None or not fix_camera(cam, action):
                self.set_status(tr("Nothing to fix here"), warn=True)
            else:
                self.set_status(tr("Done: {}. Ctrl+Z takes it back").format(
                    tr(FIX_LABELS[action])))
        except Exception as e:
            self.set_status(tr("Could not {}: {}").format(tr(FIX_LABELS[action]), e), warn=True)
        self.poll_camera()

    # -- The frame as a whole -----------------------------------------------
    def check_frame(self):
        """The Check button: walk the scene once and say what the edges of
        the frame cut and how the objects weigh. Not done on the timer: a
        big scene has many thousands of objects."""
        try:
            view = read_view()
            if view is None:
                self.frame_hints, self._frame_nodes = [], []
                self._fill_frame(tr("Make the camera view the active one to check the frame"))
                return
            items, nodes = frame_items(view)
            self.frame_hints, picks = frame_check(items)
            self._frame_nodes = [nodes[index] for index in picks]
            self._fill_frame(tr("No objects in view"))
            self.set_status(tr("Frame checked: {} objects in view").format(len(items)))
        except Exception as e:
            self.frame_hints, self._frame_nodes = [], []
            self._fill_frame()
            self.set_status(tr("Could not check the frame: {}").format(e), warn=True)

    def _fill_frame(self, note=""):
        self.frame_buttons = self._fill_rows(
            self.frame_layout, self.frame_hints,
            note or tr("Press Check to see what the frame cuts and how it is balanced"))

    def select_found(self, number):
        """The Select button of an object the check found."""
        try:
            node = self._frame_nodes[number]
            if not rt.isValidNode(node):
                self.set_status(tr("That object is gone, check again"), warn=True)
                return
            rt.select(node)
            rt.redrawViews()
            self.set_status(tr("Selected {}").format(node.name))
        except Exception as e:
            self.set_status(tr("Could not select it: {}").format(e), warn=True)
        self.poll()

    # -- Render review ------------------------------------------------------
    def ask_key(self):
        """The API key is typed here, kept in the settings of this computer
        and only ever sent to the service it belongs to."""
        dialog = KeyDialog(self, self._provider, self._key, self._model)
        run = getattr(dialog, "exec_", None) or dialog.exec     # PySide2 / PySide6
        if run():
            self.set_key(*dialog.values())

    def set_key(self, key, provider=None, model=None):
        """Take an API key. Without a service named, it is the one the key
        looks like, else the one in use; without a model, the service's own."""
        self._key = (key or "").strip()
        if provider not in PROVIDER_IDS:
            provider = guess_provider(self._key) or self._provider
        if model is None:                   # keep a model the user chose for this service
            model = self._model if provider == self._provider else ""
        self._provider, self._model = provider, (model or "").strip()
        save_text("review_key", self._key)
        save_text("review_provider", self._provider)
        save_text("review_model", self._model)
        self._sync_review()
        self.set_status(tr("API key saved") if self._key else tr("API key removed"))

    def review_model(self):
        """The model reviews are asked of: the user's, else the service's own."""
        return self._model or provider_info(self._provider)[2]

    def default_render(self):
        """The picture to review until one is chosen: the render output of
        the scene, when it is a file that exists."""
        try:
            path = str(rt.rendOutputFilename or "")
        except Exception:
            path = ""
        return path if path and os.path.isfile(path) else ""

    def choose_render(self):
        start = os.path.dirname(self._review_path or self.default_render())
        path, _filter = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("Render to review"), start, IMAGE_FILTER)
        if path:
            self.set_render(path)

    def set_render(self, path):
        path = os.path.normpath(path) if path else ""
        if path != self._review_path and self._picture is not None:
            self._picture.reject()                          # it shows the picture before
        if path != self._review_path and self._region:      # a part of another picture
            self._region = None
            save_text("review_region", "")
        self._review_path = path
        save_text("review_image", self._review_path)
        self._sync_review()

    def _language_changed(self, _index):
        save_text("review_language_" + LANG, self.review_language())
        self._sync_review()

    def _pins_toggled(self, on):
        save_text("review_pins", "on" if on else "off")
        self._show_pins()

    def _focus_changed(self, _index):
        self._focus = focus_info(self.focus_combo.currentData())[0]
        save_text("review_kind", self._focus)
        self._sync_review()

    def _note_changed(self):
        """The user's wishes are typed: kept at once, the review on show
        follows when the typing stops (see _note_timer)."""
        self._note = tidy_note(self.note_edit.toPlainText())
        save_text("review_note", self._note)
        self._note_timer.start()

    def choose_region(self):
        """The Area button: drag out the part of the picture to review."""
        self.area_btn.setChecked(bool(self._region))        # the click itself toggled it
        image = QtGui.QImage(self._review_path)
        if image.isNull():
            self.set_status(tr("Choose a rendered picture to review"), warn=True)
            return
        if self._picture is not None:       # already open: bring it to the front
            self._picture.raise_()
            self._picture.activateWindow()
            return
        # Not modal: the review is read and scrolled next to the picture. Only
        # the Review button waits for the window to close (see _sync_review).
        dialog = RegionDialog(self, image, self._region)
        dialog.setModal(False)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        dialog.accepted.connect(lambda: self.set_region(dialog.region()))
        dialog.finished.connect(self._picture_closed)
        self._picture = dialog
        dialog.show()
        self._sync_review()

    def _picture_closed(self, _result=0):
        self._picture = None
        self._sync_review()

    def set_region(self, region):
        """Review this part (x, y, w, h in shares of the picture), or all of
        it with None."""
        self._region = tidy_region(region) if region else None
        save_text("review_region", json.dumps(self._region) if self._region else "")
        self._sync_review()

    # -- An issue and its pin -------------------------------------------------
    def select_issue(self, number, reveal=False):
        """Pick an issue of the review on show, by its number: its row and
        its pin light up. Picking it again lets go of it. reveal brings the
        row into view (the pick came from the viewport)."""
        if not self.review or not 1 <= number <= len(self.review["issues"]):
            number = None
        self._issue = None if number == self._issue else number
        self._mark_issue()
        self._show_pins()
        row = self._issue_rows.get(self._issue)
        if reveal and row is not None:
            if self._collapsed:
                self.toggle_collapsed()
            self._scroll.ensureWidgetVisible(row, 0, 24)

    def _pin_clicked(self, number):
        if number != self._issue:           # a click on the pin picks, it does not let go
            self.select_issue(number, reveal=True)

    def _mark_issue(self):
        for number, row in self._issue_rows.items():
            row.setStyleSheet(
                "QWidget#issue {{ background-color: {}; border-radius: 6px; }}".format(T["select"])
                if number == self._issue else "")

    # -- Keeping a review -----------------------------------------------------
    def save_review(self):
        """The Save button: the review as a file of the user's choosing."""
        if not self.review:
            return
        path, _filter = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("Save the review"), self.review_target(), tr("Text (*.md *.txt)"))
        if path:
            self.keep_review_folder(path)
            self.export_review(path)

    def review_target(self):
        """Where the Save dialog opens: the folder the user keeps his reviews
        in when he chose one away from the renders, else next to the render."""
        folder, name = os.path.split(os.path.splitext(self._review_path)[0] + "_review")
        if self._focus != "all":
            name += "_" + self._focus
        kept = load_text("review_folder")
        if kept and os.path.isdir(kept):
            folder = kept
        return os.path.join(folder, name + ".md")

    def keep_review_folder(self, path):
        """Remember the folder of a saved review when it is not the render's
        own: the next review is offered there. Saving next to the render
        again forgets it."""
        folder = os.path.dirname(os.path.abspath(path))
        beside = os.path.dirname(os.path.abspath(self._review_path))
        same = os.path.normcase(folder) == os.path.normcase(beside)
        save_text("review_folder", "" if same else folder)

    def export_review(self, path):
        """Write the review on show as text to path, and next to it the
        picture with the pins of the issues on it."""
        review = self.review
        if not review:
            return
        details = [tr("Reviewed: {}").format(tr(focus_info(self._focus)[1]))
                   + (tr(", a part of the picture") if self._region else ""),
                   tr("Model: {}").format(self.review_model())]
        if self._note:
            details.append(tr("Asked: {}").format(self._note))
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(review_markdown(review, os.path.basename(self._review_path), details))
            picture = os.path.splitext(path)[0] + ".jpg"
            image = QtGui.QImage(self._review_path)
            if not image.isNull():
                image = image.convertToFormat(QtGui.QImage.Format_RGB32)
                frame = (0.0, 0.0, float(image.width()), float(image.height()))
                pins = [(issue["x"], issue["y"], index + 1, issue["severity"])
                        for index, issue in enumerate(review["issues"])]
                painter = QtGui.QPainter(image)
                try:
                    paint_pins(painter, frame, pins, None,
                               max(1.0, max(image.width(), image.height()) / 900.0))
                finally:
                    painter.end()
                if not image.save(picture, "JPG", 92):
                    raise OSError(picture)
        except OSError as e:
            self.set_status(tr("The review could not be saved ({}).").format(e), warn=True)
            return
        self.set_status(tr("Review saved: {}").format(os.path.basename(path)))

    # -- Text size ------------------------------------------------------------
    def open_font_menu(self):
        """Title bar button: the sizes of the text, of the panel itself and
        of a review apart."""
        menu = QtWidgets.QMenu(self)
        menu.setStyleSheet(themed(MENU_STYLE))
        for title, current, setter in (
                (tr("Panel"), self._font_size, self.set_font_size),
                (tr("Review text"), self._review_font_size, self.set_review_font_size)):
            if not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(title).setEnabled(False)
            for size in FONT_SIZES:
                action = menu.addAction("{} px".format(size))
                action.setCheckable(True)
                action.setChecked(size == current)
                action.triggered.connect(lambda _=False, s=size, f=setter: f(s))
        self._font_menu = menu              # kept: a menu without an owner is collected
        button = self.titleBarWidget().font_button
        menu.popup(button.mapToGlobal(QtCore.QPoint(0, button.height())))

    def set_font_size(self, size):
        if size not in FONT_SIZES:
            return
        self._font_size = size
        save_text("font_size", str(size))
        self.apply_theme()

    def set_review_font_size(self, size):
        if size not in FONT_SIZES:
            return
        self._review_font_size = size
        save_text("review_font_size", str(size))
        self.apply_theme()

    def review_language(self):
        """The language reviews are asked for in, as in LANGUAGES."""
        return self.language_combo.currentData()

    def set_review_language(self, language):
        if language in LANGUAGES:
            self.language_combo.setCurrentIndex(LANGUAGES.index(language))

    def _sync_review(self):
        """Bring the review block in line with the key, the picture and the
        language: a review already made for them is on show at once."""
        has_key = bool(self._key)
        self.review_tools.setVisible(has_key)
        self.key_btn.setText(tr("API key…") if not has_key else tr("Key"))
        self.key_btn.setToolTip(
            tr("Enter an API key to switch render reviews on") if not has_key
            else "{} · {}\n{}".format(provider_info(self._provider)[1], self.review_model(),
                                      tr("Change or remove the API key")))
        if not self._review_path:
            self._review_path = self.default_render()
        path = self._review_path
        name = os.path.basename(path)
        self.image_label.setText(
            (name if len(name) <= 30 else name[:14] + "…" + name[-14:])
            or tr("No picture chosen"))
        self.image_label.setToolTip(path)
        waiting = self._review_wait is not None
        self.review_btn.setEnabled(has_key and bool(path) and os.path.isfile(path) and not waiting
                                   and self._picture is None)   # the part is being chosen
        self.review_btn.setText(tr("Reviewing…") if waiting else tr("Review"))
        known = self._reviews.get(self._review_id(path)) if has_key and path else None
        self.review = known if isinstance(known, dict) else None
        self.area_btn.setChecked(bool(self._region))
        self.area_btn.setEnabled(bool(path) and os.path.isfile(path))
        self.save_btn.setVisible(self.review is not None)
        self._issue = None
        self._fill_review()

    def _review_id(self, path):
        return review_id(path, self.review_language(), self._provider, self._model,
                         self._focus, self._region, self._note)

    def _fill_review(self):
        if not self._key:
            note = tr("Optional: add an API key of Claude, ChatGPT, Gemini, Grok or OpenRouter "
                      "and a finished render gets a deep review of its composition here. "
                      "Everything above works without it.")
        elif self._review_wait is not None:
            note = tr("Reviewing the picture, this can take a minute…")
        elif not self._review_path:
            note = tr("Choose a rendered picture to review")
        else:
            note = tr("Press Review to send this picture")
        self.review_rows = review_rows(self.review) if self.review else []
        self._issue_rows = {}
        self._fill_rows(self.review_layout, self.review_rows, note, review=True)
        self._mark_issue()
        self._show_pins()

    def _show_pins(self):
        pins = []
        on = bool(self.review) and self.pins_btn.isChecked()
        if on:
            pins = [(issue["x"], issue["y"], index + 1, issue["severity"])
                    for index, issue in enumerate(self.review["issues"])]
        # The part the review is about is outlined with its pins.
        self.overlay.set_pins(pins, self._issue if on else None, self._region if on else None)

    def start_review(self):
        """Send the chosen picture; the answer arrives in _review_done."""
        path = self._review_path
        if not self._key or self._review_wait is not None or self._picture is not None:
            return
        language = self.review_language()
        try:
            if not path or not os.path.isfile(path):
                raise ReviewError(tr("Review: the picture is not there any more."))
            image_b64, media_type, size = encode_image(path)
            closeup = encode_image(path, region=self._region)[:2] if self._region else None
        except ReviewError as e:
            self.set_status(str(e), warn=True)
            return
        grids = [g[1] for g in GRIDS if self.state["grids"][g[0]]["on"] and g[0] != "crop"]
        context = review_context(size[0], size[1], [h["text"] for h in self.hints], grids,
                                 self._focus, self._region, self._note)
        self._review_wait = self._review_id(path)
        self._reviewer.start(self._review_wait, self._key, image_b64, media_type,
                             context, language, self._provider, self._model,
                             self._focus, closeup)
        self._sync_review()
        self.set_status(tr("Picture sent for review"))

    def _review_done(self, ident, review, error):
        if ident != self._review_wait:
            return
        self._review_wait = None
        if review is None:
            self.set_status(error or tr("Review: no answer."), warn=True)
        else:
            self._reviews[ident] = review
            save_cache(self._reviews)
            self.set_status(tr("Review ready: {}/10").format(review["score"]))
        self._sync_review()

    def closeEvent(self, event):
        self._camera_timer.stop()
        self._review_wait = None
        if self._picture is not None:
            self._picture.reject()
        if self._mirror_dialog is not None:
            self._mirror_dialog.reject()
        self.overlay.set_mirror(False)
        self.overlay.set_pins([])
        self.overlay.set_items([])
        self.overlay.deleteLater()
        save_state(self.state)
        save_geometry(self)
        super(ComposerDockWidget, self).closeEvent(event)


# ---------------------------------------------------------------------------
# Settings kept between sessions: grids, window position, theme
# ---------------------------------------------------------------------------
def _settings():
    # COMPOSER_SETTINGS lets the tests use a store of their own instead of
    # overwriting the user's.
    return QtCore.QSettings("AD Tools", os.environ.get("COMPOSER_SETTINGS", "Composer"))


def default_state():
    return {
        "grids": dict((key, {"on": False, "color": color, "variant": 0})
                      for key, _title, color, _variants, _tip in GRIDS),
        "divs": [4, 4], "crop": "1:1", "crop_scale": 100, "crop_shift": [0.0, 0.0],
        "opacity": 100, "width": 1,
    }


def load_state():
    """The saved state laid over the defaults, so a grid added in a later
    version or a damaged value never breaks the panel."""
    state = default_state()
    try:
        saved = json.loads(str(_settings().value("state") or "{}"))
    except Exception:
        saved = {}
    if not isinstance(saved, dict):
        return state
    variants = dict((g[0], g[3]) for g in GRIDS)
    grids = saved.get("grids")
    for key in GRID_KEYS:
        item = grids.get(key) if isinstance(grids, dict) else None
        if not isinstance(item, dict):
            continue
        state["grids"][key]["on"] = item.get("on") is True
        color = QtGui.QColor(str(item.get("color", "")))
        if color.isValid():
            state["grids"][key]["color"] = color.name()
        try:
            state["grids"][key]["variant"] = int(item.get("variant", 0)) % variants[key]
        except (TypeError, ValueError):
            pass
    try:
        divs = [min(99, max(0, int(v))) for v in saved.get("divs", [])]
        if len(divs) == 2:
            state["divs"] = divs
        state["opacity"] = min(100, max(20, int(saved.get("opacity", 100))))
        state["width"] = min(4, max(1, int(saved.get("width", 1))))
        state["crop_scale"] = min(100, max(CROP_MIN, int(saved.get("crop_scale", 100))))
    except (TypeError, ValueError):
        pass
    if saved.get("crop") in dict(CROPS):
        state["crop"] = saved["crop"]
    state["crop_shift"] = list(tidy_shift(saved.get("crop_shift")))
    return state


def save_state(state):
    try:
        _settings().setValue("state", json.dumps(state))
    except Exception as e:
        print("Composer: could not save the grids ({})".format(e))


def load_text(key):
    try:
        return str(_settings().value(key) or "")
    except Exception:
        return ""


def save_text(key, value):
    try:
        _settings().setValue(key, value)
    except Exception as e:
        print("Composer: could not save a setting ({})".format(e))


def load_region():
    """The part of the picture to review that was last chosen, or None."""
    try:
        return tidy_region(json.loads(load_text("review_region") or "null"))
    except ValueError:
        return None


def load_review_font_size():
    """Size of the text of a review: the one chosen, else the panel's."""
    try:
        size = int(load_text("review_font_size") or 0)
    except ValueError:
        size = 0
    return size if size in FONT_SIZES else load_font_size()


def load_font_size():
    try:
        size = int(load_text("font_size") or FONT_SIZES[0])
    except ValueError:
        size = FONT_SIZES[0]
    return size if size in FONT_SIZES else FONT_SIZES[0]


def load_review_account():
    """(service, API key, model) of the render reviews. A key saved by a
    version that only knew Claude is taken over as a Claude key."""
    key = load_text("review_key")
    provider = load_text("review_provider")
    if not key and not provider:
        key = load_text("anthropic_key")
    if provider not in PROVIDER_IDS:
        provider = "anthropic"
    return provider, key, load_text("review_model")


def system_language():
    """Name of the language of Windows, as in LANGUAGES ('' when unknown)."""
    try:
        return str(QtCore.QLocale.languageToString(QtCore.QLocale.system().language()))
    except Exception:
        return ""


def load_ui_language():
    """Language of the panel: the one chosen in it, else the one of Windows
    when the panel has it, else English."""
    saved = load_text("ui_language")
    if saved in dict(UI_LANGUAGES):
        return saved
    return {"Russian": "ru", "Ukrainian": "uk"}.get(system_language(), "en")


def load_language():
    """Language of the reviews: the one of the panel, unless another was
    chosen while the panel was in this language. The choice is kept per
    language of the panel, so switching the panel switches the reviews too."""
    saved = load_text("review_language_" + LANG)
    if saved in LANGUAGES:
        return saved
    return {"ru": "Russian", "uk": "Ukrainian"}.get(LANG, "English")


def load_theme_mode():
    try:
        mode = _settings().value("theme")
    except Exception:
        mode = None
    return mode if mode in ("dark", "light") else "auto"


def save_theme_mode(mode):
    try:
        _settings().setValue("theme", mode)
    except Exception as e:
        print("Composer: could not save the theme ({})".format(e))


def round_window_corners(widget):
    """Ask Windows 11 to round the corners of the floating panel
    (DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2)."""
    try:
        import ctypes
        preference = ctypes.c_int(2)
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(widget.window().winId())), 33,
            ctypes.byref(preference), ctypes.sizeof(preference))
    except Exception:
        return None


def save_geometry(widget):
    try:
        collapsed = widget._collapsed
        size = widget._expanded_size if collapsed else widget.size()
        pos = widget._expanded_pos if collapsed and widget._expanded_pos else widget.pos()
        settings = _settings()
        settings.setValue("size", size)
        settings.setValue("pos", pos)
    except Exception as e:
        print("Composer: could not save window position ({})".format(e))


def restore_geometry(widget):
    try:
        settings = _settings()
        size = settings.value("size")
        pos = settings.value("pos")
        if isinstance(size, QtCore.QSize) and size.isValid():
            widget.resize(size)
        if isinstance(pos, QtCore.QPoint):
            target = QtCore.QRect(pos, widget.size())
            for screen in QtGui.QGuiApplication.screens():
                if screen.availableGeometry().intersects(target):
                    widget.move(pos)
                    break
    except Exception as e:
        print("Composer: could not restore window position ({})".format(e))


composer = None


def main():
    global composer, LANG
    try:
        LANG = load_ui_language()
        main_window = qtmax.GetQMaxMainWindow()
        # Running the script again re-creates the module globals, so look the
        # previous panel up in Qt instead of trusting a Python variable.
        for old in main_window.findChildren(QtWidgets.QDockWidget, OBJECT_NAME):
            try:
                old.close()
            except Exception:
                pass
        for old in main_window.findChildren(QtWidgets.QWidget, OVERLAY_NAME):
            try:
                old.hide()
                old.deleteLater()
            except Exception:
                pass

        composer = ComposerDockWidget(parent=main_window)
        composer.setObjectName(OBJECT_NAME)
        composer.setFloating(True)
        restore_geometry(composer)
        composer.show()
        print("Composer {} loaded".format(VERSION))
    except Exception:
        import traceback
        print("Composer failed to start:\n{}".format(traceback.format_exc()))


def _run_isolated(path):
    """Load this file as the module MODULE_NAME and open the panel from it."""
    import importlib.util
    import sys
    spec = importlib.util.spec_from_file_location(MODULE_NAME, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    module.main()


def _restore_shared(shared, namespace):
    """Put __main__ back: drop the names this file added, restore the ones it
    replaced (they may belong to another panel that is open)."""
    for name in list(namespace):
        if name in shared:
            namespace[name] = shared[name]
        elif not name.startswith("__"):
            del namespace[name]


if __name__ == '__main__':
    try:
        # Not __file__: under python.ExecuteFile it can still name the script
        # that was run before this one. The code object knows its own file.
        _run_isolated(_run_isolated.__code__.co_filename)
    except Exception:
        import traceback
        print("Composer failed to start:\n{}".format(traceback.format_exc()))
    finally:
        _restore_shared(_SHARED, globals())
