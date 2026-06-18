# Realisation 3: лаборатория стратегий

Эта версия нужна для системного сравнения стратегий:

```text
input
-> mirror
-> несколько prompt/reference стратегий
-> генерация
-> кроп язычка
-> diff/debug sheets
-> VLM-валидация
```

Цель - не получить один случайный красивый результат, а понять, какие приемы реально помогают, а какие создают иллюзию прогресса.

## Настройка

Все ключи и модели читаются из корня:

```text
..\.env
```

## Запуск

Из папки `realisation_3`:

```powershell
..\realisation_1\.venv\Scripts\python.exe -m latch_lab.cli `
  --only-inputs input_0.png `
  --strategies all `
  --max-side 1024 `
  --image-size 1K `
  --image-aspect-ratio none `
  --critique-attempts 2
```

Точечный запуск одной стратегии:

```powershell
..\realisation_1\.venv\Scripts\python.exe -m latch_lab.cli `
  --only-inputs input_0.png `
  --strategies 03_full_output_ref `
  --no-validate
```

## Стратегии

Лестница проверяет:

- простой геометрический prompt без референсов;
- более точный prompt без чрезмерного слова `flat`;
- полный `output_0` как референс;
- полный `output_0` + кроп язычка;
- before/after пример `input_0 -> output_0`;
- VLM-spec перед генерацией;
- critique-loop с повторной генерацией.

## Что смотреть

Внутри `runs/<номер>`:

- `generation_prompt.txt` - точный prompt стратегии.
- `candidate_00.png` - сгенерированное фото.
- `candidate_latch_crop.png` - язычок крупно.
- `diff_from_mirror.png` - насколько модель тронула сцену.
- `validation.json` - оценка VLM-валидатора.
- `debug_sheet.png` - компактная визуальная проверка.

## Сохраненные результаты

Оставлены два показательных run:

- `runs/7` - проверка после исправлений white-background и aspect ratio.
- `runs/8` - full `output_0` reference + candidate loop, где видно, как повторные попытки могут уводить сцену.

## Вывод

Лучшие условия для сохранения композиции:

```text
white background
+ image_aspect_ratio=none
+ не использовать слишком тесный crop-reference как главный сигнал
```

Но даже при этом full-frame генерация нестабильна: она то делает язычок блоком, то делает его слишком “пазловым”, то начинает перерисовывать весь механизм.
