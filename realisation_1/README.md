# Realisation 1: модульный фундамент

Это первая полноценная архитектурная версия. Она нужна не как лучший визуальный результат, а как база для переиспользуемого пайплайна:

```text
input
-> preprocess
-> mirror
-> VLM-анализ проблемных регионов
-> маска / уточнение региона
-> image edit или гибридный repair
-> composite
-> validation
-> final/rejected output
```

## Настройка

Ключ OpenRouter хранится только в корне проекта:

```text
..\.env
```

Пример переменных лежит здесь:

```text
..\.env.example
```

Из этой папки можно использовать существующее окружение:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Dry-run без API

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png `
  --dry-run
```

## Полный запуск

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png
```

Артефакты пишутся в `runs/<номер>`.

## Batch по всем входам

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side-batch `
  --domain door_handle `
  --inputs `
    ..\test_work\photos\input_0.png `
    ..\test_work\photos\input_1.png `
    ..\test_work\photos\input_2.png `
    ..\test_work\photos\input_3.png
```

## Эксперимент с shape-reference

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png `
  --shape-reference-image ..\test_work\photos\output_0.png `
  --shape-reference-bbox 0.74,0.47,0.86,0.66 `
  --shape-reference-padding 24 `
  --candidates 1
```

## Что важно в этой версии

- Архитектура разделена по слоям: `core`, `domains`, `analysis`, `image_ops`, `providers`, `repair`, `tasks`.
- Предметная логика дверных ручек живет в `domains/door_handle.py`.
- Каждый этап пишет свои артефакты, поэтому можно смотреть, где именно ломается результат.
- Эта ветка тяжелее и сложнее, чем `realisation_4`, но полезна как основа для дальнейшей автоматизации.
