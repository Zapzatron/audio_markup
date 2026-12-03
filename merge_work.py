import pandas as pd
import os
from pathlib import Path

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MASTER_FILE = os.path.join(BASE_DIR, 'audio_dataset.parquet')

# 1. Загружаем Мастер-датасет и делаем колонку 'audio' главным индексом
print("Загрузка мастер-датасета...")
master_df = pd.read_parquet(MASTER_FILE).set_index('audio')
print(f"В мастер-датасете {len(master_df)} строк.")

# 2. Ищем все файлы экспорта
export_files = list(Path(BASE_DIR).glob("export_*.parquet"))
print(f"Найдено файлов экспорта: {len(export_files)}")

# 3. Поштучно обновляем Мастер-датасет
for exp_file in export_files:
    print(f"  -> Обработка файла: {exp_file.name}")
    worker_df = pd.read_parquet(exp_file).set_index('audio')

    # Обновляем только данные разметки, не затрагивая локальные пути audio_path.
    columns_to_update = ['sentence', 'language', 'status']

    worker_changed = worker_df.loc[
        worker_df['status'].isin(['completed', 'draft', 'invalid']),
        columns_to_update
    ]

    if not worker_changed.empty:
        # Считаем, сколько записей из экспорта есть в мастер-датасете.
        matched_audio = worker_changed.index.intersection(master_df.index)

        # Обновляем только совпадающие записи и только выбранные поля.
        master_df.update(worker_changed)

        print(f"     Совпавших записей в мастер-датасете: {len(matched_audio)} из {len(worker_changed)}")
    else:
        print("     Нет записей для обновления.")

# 4. Сбрасываем индекс обратно в вид колонок и сохраняем
master_df = master_df.reset_index()
master_df.to_parquet(MASTER_FILE)

print(f"\n✅ Слияние завершено! В обновленном мастер-датасете {len(master_df)} строк.")