# Realisation 4: ручная песочница промптов

Это текущая основная папка для быстрых проверок.

Пайплайн максимально короткий:

```text
input
-> белый фон вместо прозрачности
-> горизонтальное зеркало
-> prompt.md
-> OpenRouter image model
-> full-frame result
```

Масок, композитинга и validator-loop здесь нет. Это сделано специально, чтобы быстро проверять гипотезы по промптам и референсам.

## Настройка

Ключ лежит в корне проекта:

```text
..\.env
```

Если файла нет:

```powershell
cd ..
Copy-Item .env.example .env
```

## Проверить без API

```powershell
..\realisation_1\.venv\Scripts\python.exe .\run.py --prepare-only
```

Будет создан run с отзеркаленной базой и `debug_sheet.png`, но без обращения к OpenRouter.

## Базовая генерация

```powershell
..\realisation_1\.venv\Scripts\python.exe .\run.py
```

По умолчанию используется:

```text
input:  ..\test_work\photos\input_0.png
prompt: .\prompt.md
model:  OPENROUTER_IMAGE_MODEL из корневого .env
```

## Частые сценарии

Локальный отзеркаленный кроп язычка как второй image input:

```powershell
..\realisation_1\.venv\Scripts\python.exe .\run.py --local-latch-ref
```

Полный `output_0` как референс направления/формы:

```powershell
..\realisation_1\.venv\Scripts\python.exe .\run.py `
  --input ..\test_work\photos\input_1.png `
  --ref ..\test_work\photos\output_0.png `
  --keep-ref-orientation
```

Before/after пример `input_0 -> output_0`:

```powershell
..\realisation_1\.venv\Scripts\python.exe .\run.py `
  --input ..\test_work\photos\input_1.png `
  --ref ..\test_work\photos\input_0.png `
  --ref ..\test_work\photos\output_0.png `
  --keep-ref-orientation `
  --reference-role before-after
```

Только кроп правильного язычка из `output_0`:

```powershell
..\realisation_1\.venv\Scripts\python.exe .\run.py `
  --input ..\test_work\photos\input_1.png `
  --output0-latch-ref
```

Другая модель:

```powershell
..\realisation_1\.venv\Scripts\python.exe .\run.py `
  --model google/gemini-2.5-flash-image
```

## Что смотреть в run

- `02_input_mirrored.png` - база, которую модель должна сохранить.
- `prompt_used.md` - точный prompt, который ушел в API.
- `request_metadata.json` - модель, refs, seed, размеры.
- `result_00.png` - результат.
- `debug_sheet.png` - быстрый обзор input/reference/result.

## Сохраненные показательные runs

- `runs/21` - лучшее сохранение геометрии `input_0`, модель `google/gemini-2.5-flash-image`, локальный mirrored latch ref.
- `runs/24` - лучший сигнал по “другой стороне” язычка.
- `runs/28` - лучший перенос на `input_1` с полным `output_0`.
- `runs/29` - полезный негативный пример: crop-only reference ломает контекст сильнее.
- `runs/30` - короткий prompt с полным `output_0`: направление лучше, форма дрейфует.
- `runs/31` - before/after reference оказался слабее, чем один полный `output_0`.

## Практический вывод

Для новых ручных проверок начинай отсюда. Меняй `prompt.md`, запускай один из сценариев выше и сравнивай `debug_sheet.png`.

Самый полезный референс на текущих тестах - полный `output_0`, а не изолированный кроп язычка.
