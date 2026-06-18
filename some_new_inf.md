Можешь поресерчить лучшие практики того, как работают с очень точной генерацией по референсу и промпту?

Условно, мне нужно поменять язычок, так как он смотрит не в ту сторону при отзеркаливании.

Я хочу понять, можно ли решить всё четкой инструкцией по форме и промптом и, допустим, после генерации проверять норм/не норм и снова анализировать и писать в промпте, что исправить

Так скажем, делаем цикл, пока полностью не будет совпадения (мелкие элементы не в счет)

Разберу это как engineering/research-задачу по контролируемому image editing: где хватает промпта, а где нужны маски, keypoints, ControlNet/LoRA и цикл генерация→проверка→исправление.

Первый вывод уже ясен: современные edit-модели поддерживают mask/reference/multiturn, но маска часто лишь guidance. Поэтому цикл стоит строить вокруг жесткой геометрии и валидатора.

Думал на протяжении 6m 10s

Да, такой цикл имеет смысл, но я бы не ставил на “просто четкий промпт → генерация → критика → новый промпт” как на основное решение. Лучший вывод из ресерча: для точной правки по референсу промпт должен быть не главным источником геометрии, а “клеем” между маской, референсами, target-контуром и автоматической проверкой.

То есть не:

"Исправь язычок, чтобы он смотрел в правильную сторону"

а:

base image + edit mask + target silhouette + reference material + prompt + verifier loop
Главный вывод

Да, можно сделать цикл генерации и проверки, но “полностью совпадение” только через промпт почти недостижимо. Причина простая: текст плохо задает точную геометрию. Это прямо отражается в развитии современных методов: ControlNet добавляет к diffusion-моделям spatial conditioning — edges, depth, segmentation, pose и другие пространственные условия, потому что текста недостаточно для точного контроля формы. IP-Adapter тоже появился как ответ на проблему: желаемое изображение сложно получать только текстовым промптом, поэтому добавляют image prompt/reference.

Для твоей задачи я бы считал промпт не инструкцией “как нарисовать язычок с нуля”, а инструкцией к уже заданной геометрии:

“Вот область редактирования. Вот целевой контур язычка. Вот металл/освещение из оригинала. Заполни только эту форму реалистичной плоской металлической стороной язычка, не меняй ничего вокруг.”

Что считается best practice для точной генерации по референсу

Я бы разложил методы по уровню контроля.

1. Text-only prompt

Это самый слабый вариант.

Пример:

Change the latch tongue so that the flat side is visible and the bevel points in the correct direction. Preserve the rest of the mechanism.

Плюсы:

быстро;
можно получить случайно хороший результат;
удобно для чернового эксперимента.

Минусы:

модель может поменять корпус;
может изменить винты, отверстия, края;
может сделать “примерно похожий” язычок;
может исправить направление, но испортить размеры;
плохо повторяется.

Для industrial/object-editing задачи text-only я бы оставил только как baseline.

2. Masked inpainting

Это уже нормальный уровень.

Ты даешь модели:

1. изображение после mirror;
2. маску неправильного язычка / области, которую можно менять;
3. промпт, что должно появиться в этой зоне.

OpenAI Image API поддерживает edits и reference images, а также редактирование части изображения через image + mask. Но важная оговорка: в документации указано, что маска для GPT Image является prompt-based guidance, и модель может не следовать ее форме с полной точностью. У Google/Vertex AI также есть mask-based editing/inpainting для Imagen, где явно задается targeted mask area.

Для твоей задачи masked inpainting лучше, чем whole-image edit, потому что ты не даешь модели свободу трогать весь механизм.

Но одной маски все равно мало: маска говорит “где”, но не всегда говорит “какая именно форма язычка должна получиться”.

3. Mask + target silhouette

Вот это уже гораздо ближе к тому, что нужно.

Ты подаешь не только маску редактирования, но и отдельную картинку-контроль:

target_silhouette.png

Например:

черный фон, белым показана точная форма нового язычка

Или поверх изображения:

тонкая цветная линия показывает точный внешний контур язычка

Промпт тогда звучит так:

Use Image 2 as the exact target silhouette for the new latch tongue.
The generated tongue must fill this silhouette and must not extend outside it.

Это уже не “модель угадай форму”, а “модель заполни заданную форму материалом”.

В исследовательской литературе такой подход близок к shape-guided object inpainting. Например, SmartBrush прямо использует текст и shape/mask guidance для object inpainting; при точных масках модель должна заполнить всю маску объектом, описанным текстом.

Для твоей задачи это один из самых важных приемов.

4. Mask + target contour/edges + reference material

Еще лучше:

base_image.png             — зеркальное изображение без правильного язычка
edit_mask.png              — где можно менять
target_silhouette.png      — точная форма язычка
target_edges.png           — линии верхней/нижней грани, скоса, стыка
material_reference.png     — crop металла с оригинального язычка/корпуса

Это можно сделать через open-source diffusion workflow:

Stable Diffusion / SDXL / Flux-like model
+ Inpaint
+ ControlNet Canny/Lineart/Scribble
+ IP-Adapter/reference image

Или через API-модели, где ты просто подаешь несколько референсов. Например, Gemini 3 image models сейчас позволяют использовать до 14 reference images, включая объектные reference images для high-fidelity включения в итоговое изображение. OpenAI тоже рекомендует для multi-image inputs явно ссылаться на каждое изображение по индексу и описывать, как они должны взаимодействовать.

Для язычка я бы давал такие reference inputs:

Image 1: mirrored base image with the wrong latch removed.
Image 2: binary mask of the editable region.
Image 3: exact target silhouette of the correct latch tongue.
Image 4: crop of original latch/metal material for texture and lighting.
Image 5: edge guide showing top edge, bottom edge, bevel edge, and base contact line.

Это намного сильнее, чем один промпт.

5. Генерировать не весь output, а только crop язычка

Это прям must-have.

Не надо отдавать модели весь механизм в большом разрешении и надеяться, что она “только язычок поменяет”. Лучше:

1. Зеркалим изображение.
2. Удаляем неправильный язычок.
3. Берем crop вокруг язычка с запасом.
4. Генерируем только этот crop.
5. Проверяем crop.
6. Вставляем crop обратно.

Так модель не будет портить отверстия, винты и корпус. OpenAI prompting guide для edits рекомендует явно писать “change only X” и “keep everything else the same”, а также повторять список того, что нужно сохранить, на каждой итерации, чтобы уменьшить drift.

Для твоей задачи prompt должен быть “хирургическим”:

Change only the latch tongue inside the masked region.
Do not change the lock body, screw holes, plate edges, background, camera angle, lighting, contrast, or any unmasked pixels.
Можно ли сделать цикл “сгенерировал → проверил → поправил промпт”?

Да, это рабочая идея. В литературе есть похожие подходы. Например, Idea2Img — это multimodal iterative self-refinement: LMM генерирует несколько prompt-кандидатов, выбирает лучший draft image, анализирует расхождения и пишет feedback для следующей итерации.

Но я бы сделал важное уточнение:

Цикл должен менять не только промпт, но и условия генерации: маску, target silhouette, edge guide, crop, seed, denoise strength, количество кандидатов.

Если менять только текст, можно упереться в потолок. Модель может стабильно не понимать, какую именно геометрию ты хочешь. Тогда нужно не писать длиннее, а давать ей более жесткий визуальный constraint.

Как бы я построил такой цикл для язычка

Примерно так:

input image
   ↓
mirror image
   ↓
remove wrong mirrored tongue
   ↓
build target tongue mask/silhouette
   ↓
generate N candidates inside crop
   ↓
score candidates
   ↓
if pass: composite final
   ↓
if fail: produce structured feedback
   ↓
update prompt / mask / edge guide / generation params
   ↓
repeat up to K iterations

То есть:

for iteration in range(max_iters):
    candidates = generate_candidates(
        base_crop=clean_crop,
        edit_mask=target_edit_mask,
        target_silhouette=target_silhouette,
        edge_guide=edge_guide,
        material_ref=metal_reference,
        prompt=current_prompt,
        n=8
    )

    scored = [score_candidate(c) for c in candidates]
    best = max(scored, key=lambda x: x.total_score)

    if best.passes_all_hard_checks:
        return composite_back(best.image)

    feedback = analyze_failures(best)
    current_prompt = update_prompt(current_prompt, feedback)
    maybe_update_controls(feedback)

Ключ: не одна генерация на итерацию, а пачка кандидатов. Лучше сделать 8–20 вариантов и выбрать лучший, чем ждать, что одна генерация попадет идеально.

Что именно проверять после генерации

Я бы не полагался только на VLM/Gemini/GPT-vision как “судью”. Для такой задачи нужны hard CV checks.

1. Outside-mask preservation

Снаружи области язычка ничего не должно поменяться.

outside_diff = mean_abs_diff(result[outside_mask], base[outside_mask])

Если отличается корпус, винты, отверстия, фон — reject.

Это самая важная метрика, потому что модель часто “чуть-чуть улучшает” весь crop.

2. Target silhouette IoU

Нужно проверить, что сгенерированный язычок попал в целевую форму.

iou = intersection(predicted_tongue_mask, target_tongue_mask) / union(...)

Условно:

IoU > 0.92 — хорошо
IoU 0.85–0.92 — возможно
IoU < 0.85 — reject

Если модель красиво нарисовала металл, но контур не совпал — это плохой результат.

3. Direction / bevel check

Для твоей задачи это отдельный hard check.

Нужно автоматически понять:

скос направлен правильно?
плоская сторона видна?
диагональный bevel не оказался зеркально неправильным?

Можно сделать простым анализом контуров:

bevel_line = detect_diagonal_edge(tongue_crop)
slope = estimate_slope(bevel_line)

if expected_slope_sign != actual_slope_sign:
    reject

Или VLM-проверкой в JSON:

{
  "flat_face_visible": true,
  "bevel_direction_correct": true,
  "changed_body": false,
  "geometry_matches_target": true,
  "visible_artifacts": false
}

Но VLM я бы использовал как дополнительный semantic check, не как единственный judge. Визуальные модели могут ошибаться на точной пространственной локализации; даже в официальной документации OpenAI для vision-моделей отмечаются ограничения на precise spatial localization.

4. Edge continuity

Язычок не должен выглядеть наклейкой.

Проверяем область по границе:

- нет ли резкого ореола;
- совпадают ли тени;
- нет ли размытого края;
- нет ли перепада яркости на стыке с корпусом.

Простая метрика:

boundary_band = dilate(mask) - erode(mask)
seam_score = gradient_difference(result, base, boundary_band)
5. Material consistency

Плоская грань должна быть похожа на металл исходного механизма.

Проверяем Lab/HSV-распределения:

color_distance = deltaE(
    generated_tongue_flat_face,
    donor_metal_patches
)

И можно добавить perceptual similarity к материалу:

DINO / CLIP-I / LPIPS на crop-уровне

Но аккуратно: современные работы по оценке image editing показывают, что preservation-centric метрики вроде LPIPS, DINO, CLIP-I и modification-centric CLIPScore по отдельности могут быть смещены и плохо балансировать “сохранить” vs “изменить”. Поэтому для твоей задачи лучше собственная смесь hard geometry checks + локальные perceptual checks + VLM sanity check.

Как должен выглядеть prompt

Я бы писал на английском, потому что большинство image models и workflow-примеров лучше калиброваны на английских формулировках.

Пример для masked edit:

Task:
Edit only the latch tongue inside the masked region.

Inputs:
Image 1 is the mirrored lock mechanism with the incorrect latch tongue removed.
Image 2 is the editable mask.
Image 3 is the exact target silhouette for the corrected latch tongue.
Image 4 is the metal material reference from the original lock.
Image 5 is the edge guide showing the correct top edge, bottom edge, bevel edge, and base contact line.

Instructions:
Generate a realistic metal latch tongue that exactly fills the target silhouette from Image 3.
The visible main face must be the flat rectangular metal side of the latch.
The beveled/slanted face must appear only at the far tip and must point in the correct direction shown by the edge guide.
Match the original metal color, scratches, lighting, shadows, sharpness, and camera perspective.
Add a subtle contact shadow where the latch emerges from the lock body.

Hard constraints:
Change only pixels inside the editable mask.
Do not change the lock body, screw holes, plate geometry, background, camera angle, contrast, saturation, or unmasked pixels.
Do not add text, logos, extra screws, holes, seams, dents, or decorative marks.
Do not make the latch rounded, plastic, melted, blurry, or stylized.
Do not mirror the old incorrect tongue texture.

После неудачной генерации не нужно полностью переписывать prompt. Лучше добавлять короткую correction-секцию.

Например:

Correction from previous attempt:
The previous result failed because the diagonal bevel was visible across the main face.
Fix this by making the main visible surface flat and rectangular.
Keep the bevel only as a narrow slanted face at the far tip.
Preserve the same target silhouette and do not alter the lock body.

OpenAI prompting guide прямо рекомендует для сложных правок не перегружать prompt, а итеративно уточнять маленькими single-change follow-ups, при этом заново указывая критичные детали, если они начинают drift-ить.

Как писать feedback автоматически

Я бы заставил evaluator возвращать не свободный текст, а JSON:

{
  "pass": false,
  "scores": {
    "outside_mask_preservation": 0.98,
    "target_silhouette_iou": 0.87,
    "bevel_direction": 0.0,
    "material_match": 0.76,
    "seam_quality": 0.81
  },
  "hard_failures": [
    "bevel_direction_wrong",
    "silhouette_too_short"
  ],
  "prompt_patch": [
    "The latch is too short; extend it to fill the full target silhouette.",
    "The bevel direction is reversed; the slanted face must be only on the far tip, following the edge guide."
  ],
  "control_updates": {
    "increase_controlnet_edge_weight": true,
    "reduce_denoise_strength": false,
    "tighten_mask": true
  }
}

Потом следующий prompt строится программно:

current_prompt = base_prompt + "\n\nCorrection:\n" + "\n".join(prompt_patch)

Но если ошибка геометрическая, лучше обновлять не текст, а control image:

- сделать target_silhouette более контрастным;
- добавить edge guide;
- сузить mask;
- добавить negative mask для областей, куда язычок не должен заходить.
Практический workflow, который я бы пробовал
Вариант A: API-only

Подойдет, если хочется быстро проверить гипотезу через Gemini/OpenAI.

1. cv2.flip всего механизма.
2. cv2.inpaint / LaMa удалить неправильный язычок.
3. Построить target silhouette нового язычка.
4. Отдать crop + mask + silhouette + material reference в image edit API.
5. Сгенерировать 8–16 кандидатов.
6. Оценить CV-метриками.
7. Лучший вставить обратно.

Плюсы:

быстро стартовать;
мало инфраструктуры;
можно использовать современные модели с хорошим inpainting.

Минусы:

маска может соблюдаться не идеально;
API-модель может менять лишнее;
сложнее контролировать seed/denoise/ControlNet;
результат может быть нестабильным.
Вариант B: open-source ComfyUI / Diffusers

Подойдет, если нужен контроль.

Inpaint model
+ ControlNet Canny/Lineart для target_edges
+ ControlNet Segmentation/Scribble для silhouette
+ IP-Adapter для material/reference
+ low denoise
+ fixed seed batches
+ automatic scoring

Плюсы:

больше контроля;
можно фиксировать seed;
можно менять denoise strength, CFG, ControlNet weight;
можно генерировать пачки кандидатов;
легче воспроизвести на GitHub.

Минусы:

сложнее setup;
нужно подбирать веса;
качество зависит от модели и checkpoint.

Для тестового я бы, вероятно, выбрал именно это как исследовательский вариант, а deterministic геометрический renderer оставил бы как более надежный production-метод.

Где граница возможностей такого подхода

Самый важный честный пункт:

модель не знает реальную невидимую плоскую сторону язычка. Она может только синтезировать правдоподобную версию. Современные reference-guided методы как раз пытаются балансировать две вещи: геометрическую редактируемость и сохранение внешнего вида. Свежие работы по geometry-editable and appearance-preserving object composition формулируют эту проблему как необходимость одновременно менять геометрию объекта и сохранять fine-grained appearance; авторы отмечают, что компактные semantic embeddings хорошо помогают редактировать форму, но теряют детали, а pixel-aligned appearance features хорошо сохраняют внешний вид, но хуже переносят геометрию.

То есть твоя задача попадает прямо в этот сложный класс:

нужно изменить viewpoint/geometry маленькой детали,
но сохранить материал, резкость, освещение и общий объект.

Поэтому я бы не обещал “цикл будет крутиться до полного совпадения”. Более реалистично:

цикл крутится до прохождения hard checks:
- корпус не изменился;
- target contour совпал;
- направление язычка правильное;
- стык выглядит нормально;
- материал похож;
- нет видимых артефактов.
Что я бы добавил в твой отчет

Я бы описал этот подход как отдельную экспериментальную ветку:

Closed-loop constrained inpainting

Идея: использовать генеративную модель только для невидимой плоской поверхности язычка, но ограничить ее маской, целевым контуром и референсами материала.

Pipeline:

mirror image
→ remove wrong tongue
→ build target latch silhouette
→ generate local inpaint candidates
→ score candidates using CV and VLM checks
→ refine prompt/control inputs
→ select best candidate
→ composite into final image

Плюсы:

- лучше справляется с невидимой текстурой, чем чистый warp;
- можно получить реалистичный металл;
- не нужно обучать свою модель;
- цикл позволяет автоматически отбраковывать плохие варианты;
- хорошо оформляется в отчете как research/prototype.

Минусы:

- геометрия не гарантируется без silhouette/edge control;
- модель может менять лишние пиксели;
- результат не полностью детерминирован;
- prompt-only correction может застрять;
- для высокой точности все равно нужны CV hard checks.
Моя рекомендация

Я бы не делал так:

whole image → prompt → generated output → VLM says ok/not ok → prompt refinement

Я бы делал так:

mirrored body fixed пиксельно
+ generative inpainting только внутри crop язычка
+ target silhouette / edge guide
+ material reference
+ batch candidates
+ hard CV scoring
+ VLM only как дополнительный judge

То есть ответ: да, цикл можно использовать, но не как “магическое самопромптование”. Его сила будет в том, что ты формализуешь проверку:

генератор предлагает варианты,
CV-валидатор проверяет геометрию,
VLM-валидатор проверяет смысл,
prompt/control updater исправляет конкретную ошибку.

Для этой задачи лучшая формула:

Не заставлять модель понимать форму язычка из текста. Дать ей форму явно, а промптом заставить заполнить эту форму правильным металлом и освещением.

Я пробовал вот такое:

1. Зеркалим изображение.
2. Удаляем неправильный язычок.
3. Берем crop вокруг язычка с запасом.
4. Генерируем только этот crop.
5. Проверяем crop.
6. Вставляем crop обратно.

Получалось ужасно, поэтому решил генерить всю картинку, но дать четкие ограничения по изменяемой области

Понял: вероятно, маленький crop лишает модель контекста масштаба, освещения и самой детали. Разберу, как стабилизировать whole-image constrained edit и где обычно ломается crop-подход.

Думал на протяжении 4m 16s

Да, это нормальный поворот. Я бы сказал так: генерировать всю картинку ради контекста можно, но финальный результат нельзя полностью доверять генератору. Нужно сделать так, чтобы модель видела всю картинку, но в финал попадала только правка язычка.

Самая рабочая схема для твоего случая:

full image generation for context
+
strict post-compositing by mask

То есть модель может сгенерировать всю картинку, но ты потом берешь из ее результата только область язычка, а все остальное возвращаешь из исходного зеркального изображения.

Почему crop мог давать ужасный результат

Crop-подход логически правильный, но у него есть проблема: модель видит маленький фрагмент и теряет контекст.

Она уже не понимает нормально:

- какой это объект целиком;
- какой масштаб язычка относительно механизма;
- как идет свет по всему металлу;
- насколько резкие края у исходного фото;
- как язычок должен выходить из корпуса;
- что нельзя менять механическую геометрию.

В итоге она может нарисовать “металлическую штуку”, но не часть конкретного дверного механизма.

Поэтому whole-image edit может быть лучше именно как context provider. Но у него другая опасность: модель начинает незаметно менять корпус, отверстия, винты, фон и перспективу. В официальной документации OpenAI для image edits прямо указано, что маска с GPT Image используется как guidance и модель может не следовать ее форме с полной точностью. Поэтому маска в API — это не железобетонная гарантия, а подсказка. Значит, “жесткость” нужно обеспечивать не только промптом, а постобработкой.

Я бы делал так
1. Генерируешь всю картинку

На вход модели даешь:

Image 1: mirrored image with wrong tongue removed or covered by placeholder
Image 2: target tongue silhouette / guide
Image 3: original metal/latch reference
Image 4: optional edge guide

OpenAI в prompting guide рекомендует для multi-image inputs явно ссылаться на каждое изображение по индексу и описывать, как изображения должны взаимодействовать; также для surgical edits советует явно писать “change only X” и перечислять, что нужно сохранить.

Но дальше важный момент.

2. Не используешь generated image целиком

Допустим, модель вернула:

generated_full.png

Ты не берешь его как финальный output. Вместо этого делаешь:

final = mirrored_original
final[target_tongue_mask] = generated_full[target_tongue_mask]

Или мягче:

final = alpha_blend(
    base=mirrored_original,
    patch=generated_full,
    alpha=feathered_target_tongue_mask
)

То есть даже если модель изменила корпус, отверстия или фон — тебе все равно. Эти пиксели отбрасываются.

Это, на мой взгляд, лучший компромисс между твоим crop-подходом и whole-image generation.

Очень важная доработка: не оставлять дырку, а вставить грубый правильный placeholder

Я бы не давал модели просто “пустое место после удаления язычка”. Это часто приводит к ужасной генерации.

Лучше сделать так:

1. Зеркалим изображение.
2. Удаляем неправильный язычок.
3. Строим грубый правильный язычок процедурно:
   - правильный контур;
   - плоская грань;
   - простой металлический цвет;
   - легкий градиент;
   - темная линия у основания;
   - светлая верхняя грань.
4. Вставляем этот placeholder в изображение.
5. Просим модель не придумать язычок, а сделать placeholder фотореалистичным.

Это меняет задачу для модели.

Плохая постановка:

“Нарисуй правильный язычок вот здесь.”

Хорошая постановка:

“Вот уже стоит правильный по форме язычок-заглушка. Сделай его реалистичным металлом, сохранив точный контур и положение.”

Модель гораздо лучше справляется с refine / make realistic, чем с invent exact mechanical geometry.

Пайплайн, который я бы реально пробовал
input
  ↓
mirror
  ↓
detect/remove wrong mirrored tongue
  ↓
build correct target tongue geometry
  ↓
insert rough placeholder tongue
  ↓
whole-image edit with strict prompt
  ↓
take generated pixels only inside target tongue mask
  ↓
blend seam
  ↓
validate

То есть:

mirrored = mirror(input_img)

wrong_mask = mirror(original_tongue_mask)
clean = remove_wrong_tongue(mirrored, wrong_mask)

target_mask, target_edges = build_correct_tongue_geometry(...)
placeholder = render_simple_correct_tongue(clean, target_mask, target_edges)

generated = image_model_edit(
    image=placeholder,
    references=[target_mask, target_edges, metal_reference],
    prompt=prompt
)

final = composite_only_mask(
    base=mirrored,
    generated=generated,
    mask=target_mask
)

Важная разница:

модель получает всю картинку,
но финальный output контролируешь ты.
Я бы разделил маски на 3 типа

Это прям полезно.

1. Generation mask

Область, где модели разрешено думать и менять пиксели.

Она может быть чуть больше язычка:

язычок + 5–20 px вокруг

Зачем: чтобы модель нормально сделала стык, тень, край у корпуса.

2. Target tongue mask

Точный контур нового язычка.

Это геометрическая форма, которую должен занимать финальный язычок.

3. Composite mask

Маска, по которой ты реально берешь пиксели из generated image.

Она обычно такая:

target_tongue_mask
+ маленький feather 1–3 px
+ возможно узкая зона contact shadow

То есть:

generation_mask  >  composite_mask  ≈  target_tongue_mask

Это важно. Если generation mask слишком маленькая — будет шов. Если composite mask слишком большая — ты начнешь тащить в финал лишние изменения модели.

Самый сильный прием: placeholder-to-real

Я бы сделал именно его.

Схема:

mirrored image
+
wrong tongue removed
+
rough correct tongue inserted

Placeholder может быть довольно примитивный:

- правильный четырехугольник плоской грани;
- маленькая скошенная грань на конце;
- цвет взят из исходного металла;
- шум/царапины перенесены из корпуса;
- края нарисованы резкими линиями;
- тень у основания.

Потом prompt:

Make only the temporary latch tongue photorealistic.
Keep its exact silhouette, length, angle, and position.
Do not move its edges.
Do not change the lock body or background.
Match the original brushed metal, lighting, scratches, sharpness, and shadows.

Это лучше, чем просить модель “понять” форму по тексту.

Пример промпта для whole-image edit

Я бы писал примерно так:

You are editing a mirrored photo of a metal door lock mechanism.

The image already contains a temporary placeholder for the corrected latch tongue.
Edit only this temporary latch tongue area.

Your task:
Make the placeholder latch tongue look like a real metal latch tongue from the same mechanism.

Hard constraints:
- Preserve the exact position, silhouette, length, thickness, and angle of the placeholder tongue.
- The main visible face must be a flat rectangular metal face.
- The beveled/slanted face must appear only at the far tip.
- The bevel must not be mirrored back to the wrong direction.
- Match the surrounding metal color, scratches, lighting, camera sharpness, and perspective.
- Add a subtle contact shadow where the tongue exits the lock body.
- Do not change the lock body, screw holes, plate edges, background, camera angle, contrast, saturation, or any unmasked area.
- Do not add extra holes, screws, logos, text, dents, seams, melted edges, or decorative elements.

The final image should look like the original photo, except that the latch tongue is now physically correct.

Если даешь дополнительные изображения:

Image 1: full mirrored lock mechanism with a temporary corrected latch placeholder.
Image 2: exact binary silhouette of the corrected latch tongue.
Image 3: edge guide showing the top edge, bottom edge, base contact line, and bevel edge.
Image 4: original metal reference crop for color, scratches, and lighting.

Use Image 2 and Image 3 as strict geometric guides.
Use Image 4 only for material appearance.
Но: не надо надеяться, что prompt полностью удержит геометрию

Текст сам по себе плохо задает точную форму. Это ровно причина, почему появились методы со spatial conditioning: ControlNet добавляет к diffusion-моделям пространственные условия вроде edges, depth, segmentation, pose, потому что сложные формы и layout трудно точно выразить одним текстом. Более новые работы вроде ControlNet++ также отмечают, что даже conditional generation может отклоняться от заданных условий, и улучшают контроль через consistency feedback.

Для твоей задачи вывод такой:

prompt = инструкция по материалу и запретам
mask/silhouette/edges = инструкция по форме
post-composite = гарантия, что остальное не изменилось
CV-checks = гарантия, что результат можно принять
Как использовать whole-image generation, но защититься от drift

После генерации делай такие проверки.

Проверка 1: модель не уехала относительно базы

Иногда whole-image output чуть сдвигается, масштабируется или меняет перспективу. Если ты потом просто вставишь пиксели по маске, будет микросдвиг.

Решение:

generated_full → align to mirrored_original

Можно использовать:

- ORB/SIFT keypoints по корпусу;
- ECC alignment;
- phase correlation;
- homography/affine transform.

После alignment уже брать пиксели внутри target mask.

Проверка 2: outside-mask difference

Даже если ты не берешь внешние пиксели, полезно знать, насколько модель “поплыла”.

outside = ~generation_mask
diff = mean_abs_diff(generated[outside], placeholder[outside])

Если diff огромный, значит модель не соблюдает задачу. Такой кандидат можно отбраковывать.

Проверка 3: silhouette IoU

Сегментируешь язычок в generated image и сравниваешь с target mask:

IoU > 0.90–0.95

Если язычок красивый, но форма другая — reject.

Проверка 4: bevel direction

Это главный hard-check:

- есть ли диагональный скос?
- находится ли он на нужном конце?
- не вернула ли модель старую зеркальную геометрию?

Можно проверять edge detector-ом или vision-моделью в JSON.

Проверка 5: seam quality

Проверяешь границу composite mask:

- нет ли ореола;
- нет ли размытия;
- нет ли резкой разницы яркости;
- не выглядит ли язычок наклейкой.
Итерационный цикл я бы строил не только через prompt

Твой вариант:

generate → check → prompt says what to fix → generate again

имеет смысл, но я бы добавил:

generate → check → update prompt OR update visual guide OR update placeholder OR update mask

Потому что если ошибка геометрическая, текст может не помочь.

Например:

Ошибка	Что менять
Язычок не той формы	target silhouette / placeholder
Скос снова не туда	edge guide + prompt correction
Модель меняет корпус	post-composite + stronger preserve prompt
Язычок выглядит как пластик	material reference + prompt про brushed metal
Язычок выглядит наклейкой	wider generation mask, smaller composite mask, contact shadow
Размытие	high quality, sharper placeholder edges, reject blurry candidates
Модель игнорирует маленькую деталь	увеличить resolution / дать zoomed reference рядом / добавить annotated guide

То есть ошибка “не попали в форму” лечится не фразой:

make the latch more correct

а визуальной подсказкой:

вот точный контур, вот ребра, вот placeholder, не двигай их
Крутой трюк: дать модели full image + enlarged guide panel

Если язычок маленький, модель может плохо понять его. Можно сделать временный canvas:

слева: full image
справа: увеличенный crop зоны язычка
снизу: target silhouette / edge guide

И prompt:

Edit the latch tongue in the full image using the enlarged reference panel.
The final output must be only the full image, without the reference panel.

Но тут есть риск, что модель оставит панель или начнет менять layout. Если API поддерживает multi-image input, лучше давать guide отдельными images, а не склеивать в один canvas. OpenAI Image API поддерживает edits существующих изображений, а Responses API поддерживает multi-turn editing и image inputs in context; Gemini image models тоже рассчитаны на conversational image generation/editing with text and images.

Мой рекомендуемый вариант для твоего эксперимента

Я бы сейчас попробовал не “удалить язычок → сгенерить новый”, а вот так:

1. mirror исходника
2. удалить неправильный язычок
3. процедурно вставить правильный rough tongue
4. whole-image edit:
   "make only the temporary latch tongue photorealistic"
5. сгенерировать 8–16 кандидатов
6. выровнять generated к mirrored base, если есть сдвиг
7. взять из generated только target_tongue_mask
8. blend по краям
9. CV/VLM проверка

Это сильнее, чем просто whole-image edit с маской, потому что модель уже видит правильную форму, а не должна ее выводить из текста.

Как это описать в отчете

Я бы назвал подход:

Full-context constrained generation with mask-gated compositing

Или:

Placeholder-guided full-image inpainting

Описание:

Instead of generating a small crop, the full mirrored image is used as model context. A rough geometrically correct latch placeholder is inserted into the image. The generative model is asked only to make this placeholder photorealistic while preserving its silhouette. The final image is not taken directly from the model output: only pixels inside the strict latch mask are composited back onto the deterministic mirrored base image.

Плюсы:

- модель видит весь механизм и лучше понимает свет/материал;
- корпус не портится, потому что вне маски берутся исходные пиксели;
- форма язычка задается placeholder/silhouette, а не только prompt;
- можно генерировать много кандидатов и выбирать лучший;
- хорошо объясняется как controlled generative branch.

Минусы:

- модель все еще может не удержать точный контур;
- нужна постобработка и проверка;
- скрытая плоскость язычка все равно синтезируется, а не восстанавливается;
- возможны швы на границе вставки;
- без placeholder результат часто будет хуже.

Мой главный совет: не генерить “новый язычок из пустоты”. Сначала создай грубый правильный язычок сам, пусть даже некрасивый. А модель используй как “фотореалистичный полировщик” этой правильной формы. Это гораздо ближе к требованиям тестового, чем попытка добиться точной механической геометрии одним промптом.