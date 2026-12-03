import os
import re
import numpy as np
import pandas as pd
import streamlit as st


# --- НАСТРОЙКИ ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(BASE_DIR, "audio")
OUTPUT_FILE = os.path.join(BASE_DIR, "audio_dataset.parquet")
start_export_filename = "export"


# Язык по умолчанию для НОВЫХ файлов ("" - не выбран)
GLOBAL_DEFAULT_LANG = ""

LANGUAGE_OPTIONS = ["ukrainian", "russian", "other"]

STATUS_OPTIONS = ["completed", "draft", "new", "invalid"]

os.makedirs(AUDIO_DIR, exist_ok=True)


# Кэшируем сканирование файлов
@st.cache_data
def get_all_audio_files(audio_dir):
    files = []
    for root, dirs, files_in_dir in os.walk(audio_dir):
        for file in files_in_dir:
            if file.lower().endswith(('.wav', '.mp3', '.flac', '.m4a', '.ogg')):
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, audio_dir).replace("\\", "/")
                files.append({'rel_path': rel_path, 'full_path': full_path})
    return files


all_files = get_all_audio_files(AUDIO_DIR)

# 1. Загружаем или создаем базовый датасет
if os.path.exists(OUTPUT_FILE):
    df = pd.read_parquet(OUTPUT_FILE)
    if 'status' not in df.columns:
        df['status'] = 'completed'
else:
    df = pd.DataFrame(columns=['audio', 'audio_path', 'sentence', 'language', 'status'])

# 2. СИНХРОНИЗАЦИЯ: Добавляем новые файлы
existing_files = set(df['audio'].tolist())
new_rows = []
for item in all_files:
    if item['rel_path'] not in existing_files:
        new_rows.append({
            "audio": item['rel_path'],
            "audio_path": item['full_path'],
            "sentence": "",
            "language": GLOBAL_DEFAULT_LANG,
            "status": "new"
        })

if new_rows:
    df = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)
    df.to_parquet(OUTPUT_FILE)

# Быстрый словарь статусов для O(1) поиска
status_map = dict(zip(df['audio'], df['status']))


def get_status(rel_path):
    return status_map.get(rel_path, 'new')


# Функция для естественной сортировки
def natural_sort_key(name):
    return [int(c) if c.isdigit() else c.lower() for c in re.split(r'(\d+)', name)]


st.set_page_config(page_title="Audio Labeling", layout="wide")

# --- ОПРЕДЕЛЕНИЕ ТЕМЫ (для подсветки изменений) ---
def get_theme_mode():
    """Возвращает 'light' или 'dark' — активную тему Streamlit.
    Основной способ: st.context.theme.base (Streamlit >= 1.44).
    Fallback: тема из .streamlit/config.toml. Иначе — считаем светлой."""
    base = None
    try:
        base = st.context.theme.base  # 'light' | 'dark'
    except Exception:
        pass
    if base not in ("light", "dark"):
        try:
            base = st.get_option("theme.base")
        except Exception:
            base = None
    return base if base in ("light", "dark") else "light"


# Подсветка изменённых ячеек: задаём И фон, И цвет текста.
# Фоны подобраны так, что текст читается даже если Streamlit
# проигнорирует свойство color (старые версии поддерживают не все стили).
HIGHLIGHT_STYLES = {
    "light": "background-color: #FFFF99; color: #1A1A1A;",
    "dark":  "background-color: #5C551B; color: #F5EECB;",
}
HIGHLIGHT_CSS = HIGHLIGHT_STYLES[get_theme_mode()]

# Инициализация состояний навигации
if 'selected_file' not in st.session_state:
    st.session_state.selected_file = None
if 'current_dir' not in st.session_state:
    st.session_state.current_dir = ""  # Текущая открытая папка в менеджере

# --- БОКОВАЯ ПАНЕЛЬ ---
st.sidebar.header("Навигация")
app_mode = st.sidebar.radio("Режим:", ["📝 Разметка", "📊 Просмотр датасетов"])

# Статистика
status_counts = df['status'].value_counts().to_dict()
total_files = len(df)
completed = status_counts.get('completed', 0)
drafts = status_counts.get('draft', 0)
news = status_counts.get('new', 0)
invalid_voice_audio = status_counts.get('invalid', 0)
st.sidebar.metric("Всего файлов", total_files)
st.sidebar.write(f"✅ Завершено: {completed} | ⏳ Черновики: {drafts} | ⬜ Новые: {news}| Неразборчиво: {invalid_voice_audio}")

# --- БЛОК ЭКСПОРТА РАБОТЫ ---
st.sidebar.divider()
st.sidebar.subheader("Синхронизация работы")
worker_name = st.sidebar.text_input("Имя разметчика", value="operator_1")

if st.sidebar.button("📤 Экспортировать размеченные файлы"):
    # Отбираем только те файлы, которые были изменены (не 'new')
    my_work = df[df['status'].isin(['completed', 'draft', 'invalid'])].copy()

    if not my_work.empty:
        export_filename = f"{start_export_filename}__{worker_name}__{pd.Timestamp.now().strftime('%d-%m-%Y_%H-%M')}.parquet"
        export_path = os.path.join(BASE_DIR, export_filename)
        my_work.to_parquet(export_path)
        st.sidebar.success(f"✅ Сохранено {len(my_work)} строк в файл:\n{export_filename}")
        st.sidebar.info("Передайте этот файл главному.")
    else:
        st.sidebar.warning("Нет размеченных данных для экспорта.")

# ==========================================
# РЕЖИМ 1: РАЗМЕТКА
# ==========================================
if app_mode == "📝 Разметка":
    # Функция для получения статуса папки: "completed", "draft", "new" или "partial"
    def get_folder_status(folder_path, all_df):
        # Фильтруем файлы внутри этой папки по пути (начинаются с folder_path/)
        folder_files = all_df[all_df['audio'].str.startswith(f"{folder_path}/")]['status']

        if folder_files.empty:
            return 'new'  # Если нет файлов — новая папка

        status_counts = folder_files.value_counts()

        # Все файлы завершены или неразборчивы
        if len(status_counts) == 1 and status_counts.index[0] in ('completed', 'invalid'):
            return status_counts.index[0]

        # Если есть только completed и invalid (без draft), то считаем как completed
        if len(status_counts) == 2 and 'completed' in status_counts.index and 'invalid' in status_counts.index:
            return 'completed'
        # Есть смешанные статусы (часть не размечена)
        else:
            return 'partial'

    st.title("🎧 Аудио разметка")

    if not all_files:
        st.warning(f"В папке {AUDIO_DIR} не найдено аудиофайлов.")
        st.stop()

    # --- БЫСТРЫЙ ФАЙЛОВЫЙ МЕНЕДЖЕР ---
    st.sidebar.divider()
    st.sidebar.write("**Папка:**", f"`{st.session_state.current_dir or 'audio'}`")

    if st.session_state.current_dir:
        if st.sidebar.button("⬆️ Вверх", width="stretch"):
            # Поднимаемся на одну директорию вверх
            st.session_state.current_dir = "/".join(st.session_state.current_dir.split("/")[:-1])
            st.rerun()

    # Получаем содержимое текущей папки
    dirs_in_current = set()
    files_in_current = []
    prefix = st.session_state.current_dir + "/" if st.session_state.current_dir else ""

    for item in all_files:
        rel = item['rel_path']
        if prefix:
            if not rel.startswith(prefix):
                continue
            remainder = rel[len(prefix):]
        else:
            remainder = rel

        if "/" in remainder:
            dirs_in_current.add(remainder.split("/")[0])
        else:
            files_in_current.append({'rel_path': rel, 'full_path': item['full_path'], 'name': remainder})

    # Сортируем
    sorted_dirs = sorted(list(dirs_in_current), key=natural_sort_key)
    sorted_files = sorted(files_in_current, key=lambda x: natural_sort_key(x['name']))

    # Отрисовываем папки с учетом их статуса
    for d in sorted_dirs:
        full_folder_path = os.path.join(st.session_state.current_dir, d).replace("\\", "/")

        # Получаем статус папки
        folder_status = get_folder_status(full_folder_path, df)

        if folder_status == 'completed':
            icon = "✅"
        elif folder_status == 'draft':
            icon = "⏳"
        elif folder_status == 'partial':
            icon = "⬜"  # Неполностью размечена
        else:
            icon = "⬜"

        if st.sidebar.button(f"{icon} 📁 {d}", key=f"dir_{st.session_state.current_dir}_{d}", width="stretch"):
            st.session_state.current_dir = os.path.join(st.session_state.current_dir, d).replace("\\", "/")
            st.rerun()

    # Отрисовываем файлы
    for f in sorted_files:
        status = get_status(f['rel_path'])
        if status == 'completed':
            icon = "✅"
        elif status == 'draft':
            icon = "⏳"
        elif status == 'invalid':
            icon = "❌"
        else:
            icon = "⬜"

        if st.sidebar.button(f"{icon} {f['name']}", key=f"file_{f['rel_path']}", width="stretch"):
            st.session_state.selected_file = f
            st.rerun()

    # --- ГЛАВНАЯ ОБЛАСТЬ ---
    if st.session_state.selected_file:
        selected_file_info = st.session_state.selected_file
        selected_rel_path = selected_file_info['rel_path']
        selected_full_path = selected_file_info['full_path']

        st.header(f"Текущий файл: {selected_rel_path}")
        st.audio(selected_full_path)

        existing_record = df[df['audio'] == selected_rel_path]
        if not existing_record.empty:
            default_text = existing_record.iloc[0]['sentence']
            current_lang = existing_record.iloc[0]['language']
        else:
            default_text = ""
            current_lang = GLOBAL_DEFAULT_LANG

        with st.form("annotation_form"):
            sentence = st.text_area("Распознанный текст (проверьте и исправьте):", value=default_text, height=150)

            # Безопасный выбор индекса: если язык пустой или кривой, индекс будет None (ничего не выбрано)
            current_lang_index = LANGUAGE_OPTIONS.index(current_lang) if current_lang in LANGUAGE_OPTIONS else None
            language = st.radio("Язык аудио:", LANGUAGE_OPTIONS, horizontal=True, index=current_lang_index)

            # col1, col2 = st.columns([1, 5])
            col1, col2, col3 = st.columns([1, 1, 1])
            with col1:
                submitted = st.form_submit_button("💾 Сохранить", type="primary")
            with col2:
                draft_btn = st.form_submit_button("📝 Черновик")
            with col3:
                invalid_btn = st.form_submit_button("❌ Неразборчиво")

            if submitted or draft_btn or invalid_btn:
                if submitted:
                    new_status = 'completed'
                elif draft_btn:
                    new_status = 'draft'
                else:  # invalid_btn
                    new_status = 'invalid'

                # Если язык не был выбран (None), записываем пустую строку
                lang_to_save = language if language is not None else ""

                if not existing_record.empty:
                    df.loc[df['audio'] == selected_rel_path, 'sentence'] = sentence
                    df.loc[df['audio'] == selected_rel_path, 'language'] = lang_to_save
                    df.loc[df['audio'] == selected_rel_path, 'status'] = new_status
                else:
                    new_row = pd.DataFrame([{
                        "audio": selected_rel_path,
                        "audio_path": selected_full_path,
                        "sentence": sentence,
                        "language": lang_to_save,
                        "status": new_status
                    }])
                    df = pd.concat([df, new_row], ignore_index=True)

                # Обновляем словарь статусов для быстрой перерисовки sidebar
                status_map[selected_rel_path] = new_status

                # # Добавим колонку folder_status в DataFrame (если ещё не существует)
                # if 'folder_status' not in df.columns:
                #     df['folder_status'] = ''

                # --- ОБНОВЛЕНИЕ СТАТУСА ПАПКИ ---
                # Нам не нужно сохранять folder_status в DataFrame - он пересчитывается каждый раз при показе
                # folder_path = os.path.dirname(selected_rel_path)
                # if folder_path:
                #     # Обновляем статус папки
                #     current_folder_status = get_folder_status(folder_path, df)
                #
                #     # Найдем все записи внутри этой папки и установим им folder_status
                #     mask = df['audio'].str.startswith(f"{folder_path}/")
                #     df.loc[mask, 'folder_status'] = current_folder_status

                df.to_parquet(OUTPUT_FILE)
                st.success(f"Сохранено ({new_status}): {selected_rel_path}")
                st.rerun()
    else:
        st.info("👈 Выберите аудиофайл в проводнике слева.")
# ==========================================
# РЕЖИМ 2: ПРОСМОТР И РЕДАКТИРОВАНИЕ ДАТАСЕТОВ
# ==========================================
elif app_mode == "📊 Просмотр датасетов":
    st.title("📊 Просмотр и редактирование датасетов")

    # Выбор источника данных
    data_source = st.radio(
        "Источник данных:",
        ["📝 Основной датасет (редактируемый)", "📂 Открыть другой файл (только просмотр)"],
        horizontal=True
    )

    is_main = (data_source == "📝 Основной датасет (редактируемый)")
    current_df = None
    total_rows = 0
    external_dataset = None

    if is_main:
        if df.empty:
            st.info("Основной датасет пуст.")
            st.stop()

        current_df = df.copy()
        total_rows = len(current_df)

        col1, col2 = st.columns([1, 3])
        with col1:
            filter_status = st.selectbox("Фильтр по статусу:", ["Все"] + STATUS_OPTIONS)

        if filter_status != "Все":
            current_df = current_df[current_df['status'] == filter_status]
            total_rows = len(current_df)

    else:
        import pyarrow.parquet as pq
        import pyarrow.dataset as pds
        import pyarrow as pa

        default_path = st.session_state.get('view_parquet_path', "")
        file_path = st.text_input("Полный путь к файлу (.parquet):", value=default_path)

        if file_path and os.path.exists(file_path) and file_path.lower().endswith('.parquet'):
            st.session_state['view_parquet_path'] = file_path
            st.success(f"Файл найден: `{os.path.basename(file_path)}`")
            try:
                external_dataset = pds.dataset(file_path, format="parquet")
                pf = pq.ParquetFile(file_path)
                total_rows = pf.metadata.num_rows
                st.write(
                    f"**Размер файла:** {os.path.getsize(file_path) / (1024 ** 3):.2f} ГБ | **Всего записей:** {total_rows}")
            except Exception as e:
                st.error(f"Ошибка чтения: {e}")
                st.stop()
        else:
            st.info("Укажите путь к файлу для просмотра.")
            st.stop()

    if total_rows > 0:
        # --- ПАГИНАЦИЯ ---
        PAGE_SIZE = 50
        total_pages = max(1, (total_rows + PAGE_SIZE - 1) // PAGE_SIZE)

        col_page, col_info = st.columns([1, 2])
        with col_page:
            page_num = st.number_input("Страница", min_value=1, max_value=total_pages, value=1, step=1)
        with col_info:
            st.markdown(
                f"<div style='margin-top: 30px; font-size: 16px;'>Страница <b>{page_num}</b> из <b>{total_pages}</b></div>",
                unsafe_allow_html=True)

        start_idx = (page_num - 1) * PAGE_SIZE
        end_idx = min(start_idx + PAGE_SIZE, total_rows)

        # --- ПОЛУЧЕНИЕ ДАННЫХ СТРАНИЦЫ ---
        if is_main:
            page_df = current_df.iloc[start_idx:end_idx].copy()
            # Гарантируем, что пустых статусов нет (заменяем на "new")
            page_df['status'] = page_df['status'].replace("", "new").fillna("new")
        else:
            with st.spinner(f'Чтение строк {start_idx} - {end_idx}...'):
                indices = pa.array(range(start_idx, end_idx))
                table = external_dataset.take(indices)
                page_df = table.to_pandas()

        # Добавляем колонку ID
        page_df.insert(0, 'id', page_df.index + 1)

        # Настройка колонок
        column_config = {
            "id": st.column_config.NumberColumn("ID", disabled=True, width="small"),
            "audio": st.column_config.TextColumn("Путь/Имя файла", disabled=True, width="medium"),
            "audio_path": None,
            "sentence": st.column_config.TextColumn("Текст", width="large"),
            "language": st.column_config.SelectboxColumn("Язык", options=LANGUAGE_OPTIONS, width="small"),
            "status": st.column_config.SelectboxColumn("Статус", options=STATUS_OPTIONS, width="small")
        }

        # --- ОБРАБОТКА ВНЕШНИХ ФАЙЛОВ (скрытие байтов) ---
        playable_items = {}
        if not is_main and 'audio' in page_df.columns:
            # 1. Сначала собираем объекты для прослушивания, пока данные не замаскированы
            for idx, row in page_df.iterrows():
                audio_data = row.get('audio')
                path_data = row.get('audio_path')
                playable_obj = None
                name = ""

                # Проверка путей (строки)
                if isinstance(audio_data, str):
                    name = audio_data
                    if os.path.exists(audio_data):
                        playable_obj = audio_data
                    elif os.path.exists(os.path.join(AUDIO_DIR, audio_data)):
                        playable_obj = os.path.join(AUDIO_DIR, audio_data)
                elif isinstance(path_data, str) and os.path.exists(path_data):
                    name = path_data
                    playable_obj = path_data

                # Проверка словарей Hugging Face
                elif isinstance(audio_data, dict):
                    if 'path' in audio_data and audio_data['path']:
                        name = audio_data['path']
                    if 'bytes' in audio_data and audio_data['bytes']:
                        playable_obj = audio_data['bytes']
                    elif 'array' in audio_data and isinstance(audio_data['array'], np.ndarray):
                        sr = audio_data.get('sampling_rate', 16000)
                        playable_obj = (audio_data['array'], sr)  # Кортеж для st.audio

                # Проверка сырых байтов
                elif isinstance(audio_data, bytes):
                    name = "Встроенное аудио"
                    playable_obj = audio_data

                if playable_obj is not None:
                    playable_items[idx] = {
                        "obj": playable_obj,
                        "name": name if name else "Встроенное аудио"
                    }


            # Функция маскировки (оставляем как было)
            def safe_audio(val):
                if isinstance(val, dict):
                    if 'path' in val and val['path']:
                        return f"[Файл: {val.get('path', '')}]"
                    elif 'array' in val:
                        return f"[Массив: {len(val.get('array', []))} значений]"
                    elif 'bytes' in val:
                        return f"[Байты: {len(val.get('bytes', b''))} байт]"
                    return "[Словарь]"
                elif isinstance(val, bytes):
                    return f"[Байты: {len(val)} байт]"
                elif isinstance(val, np.ndarray):
                    return f"[Массив: {len(val)} значений]"
                elif isinstance(val, str):
                    return val
                return str(val)[:50]


            # 2. Маскируем колонку для безопасного отображения в таблице
            page_df['audio'] = page_df['audio'].apply(safe_audio)

        # --- ОТРИСОВКА ТАБЛИЦЫ И ЛОГИКА ИЗМЕНЕНИЙ ---
        if is_main:
            # 1. Подготовка данных для отображения
            page_df['_orig_idx'] = page_df.index
            page_df = page_df.reset_index(drop=True)
            page_df.index = page_df.index + 1

            # 2. Настройка колонок
            column_config = {
                "audio": st.column_config.TextColumn("Путь/Имя файла", disabled=True, width="medium"),
                "audio_path": None,
                "id": None,
                "_orig_idx": None,
                "sentence": st.column_config.TextColumn("Текст", width="large"),
                "language": st.column_config.SelectboxColumn("Язык", options=[""] + LANGUAGE_OPTIONS, width="small"),
                "status": st.column_config.SelectboxColumn("Статус", options=STATUS_OPTIONS, width="small")
            }

            # Счетчик для сброса состояния data_editor
            if "ds_editor_key" not in st.session_state:
                st.session_state.ds_editor_key = 0

            # 3. Отрисовка интерактивной таблицы
            edited_df = st.data_editor(
                page_df,
                column_config=column_config,
                width="stretch",
                num_rows="fixed",
                key=f"data_editor_main_{st.session_state.ds_editor_key}",  # Динамический ключ
                hide_index=False
            )

            st.divider()

            # 4. ЛОГИКА ВЫДЕЛЕНИЯ ИЗМЕНЕНИЙ (С НОРМАЛИЗАЦИЕЙ)
            cols_to_check = [c for c in page_df.columns if c != '_orig_idx']


            # Функция нормализации: превращает NaN и None в пустую строку для честного сравнения
            def normalize_df(df_in):
                df_out = df_in.copy()
                for col in cols_to_check:
                    df_out[col] = df_out[col].fillna("").astype(str).str.strip()
                return df_out


            norm_edited = normalize_df(edited_df)
            norm_page = normalize_df(page_df)

            changed_mask = (norm_edited[cols_to_check] != norm_page[cols_to_check]).any(axis=1)
            changed_rows = edited_df[changed_mask].copy()

            if not changed_rows.empty:
                st.warning(f"⚠️ Обнаружено изменений: {len(changed_rows)}. Проверьте ячейки ниже перед сохранением:")

                def highlight_changes(edited_series, original_series):
                    return [
                        HIGHLIGHT_CSS if str(e_val).strip() != str(o_val).strip() else ''
                        for e_val, o_val in zip(edited_series, original_series)
                    ]

                styler = changed_rows.style
                for col in cols_to_check:
                    orig_col = page_df.loc[changed_rows.index, col]
                    styler = styler.apply(highlight_changes, args=(orig_col,), subset=[col])

                st.dataframe(styler, width="stretch", height=min(200, 40 + len(changed_rows) * 35))

                # 5. Кнопка сохранения
                if st.button("💾 Сохранить изменения в Parquet", type="primary"):
                    edited_df_to_save = edited_df.set_index('_orig_idx')

                    # Заменяем NaN на пустые строки для текста и языка
                    edited_df_to_save = edited_df_to_save.fillna("")

                    # Жёстко гарантируем, что статус не пустой
                    edited_df_to_save['status'] = edited_df_to_save['status'].replace("", "new")

                    # Полностью перезаписываем измененные строки
                    df.loc[edited_df_to_save.index] = edited_df_to_save

                    df.to_parquet(OUTPUT_FILE)

                    # Увеличиваем ключ, чтобы Streamlit забыл старые изменения
                    st.session_state.ds_editor_key += 1
                    st.success("✅ Изменения успешно сохранены в базу!")
                    st.rerun()
            else:
                st.info("Изменений не обнаружено. Отредактируйте ячейку в таблице выше, чтобы увидеть подсветку.")

            # 6. ПЛЕЕР ПОД ТАБЛИЦЕЙ
            st.divider()
            st.subheader("🎧 Прослушать аудио")

            ids_options = [f"{idx} ({row['audio']})" for idx, row in page_df.iterrows()]

            if ids_options:
                selected_opt = st.selectbox("Выберите ID для прослушивания:", ids_options, index=0)
                selected_id = int(selected_opt.split(' ')[0])

                if selected_id:
                    row_to_play = page_df.loc[[selected_id]]
                    if not row_to_play.empty:
                        relative_audio_path = row_to_play.iloc[0]['audio']
                        audio_path_to_play = os.path.join(AUDIO_DIR, relative_audio_path)

                        if pd.notna(audio_path_to_play) and os.path.exists(str(audio_path_to_play)):
                            st.audio(str(audio_path_to_play))
                        else:
                            st.error(f"Файл не найден: {audio_path_to_play}")
        else:
            # --- ОТРИСОВКА ВНЕШНИХ ДАТАСЕТОВ ---
            st.dataframe(page_df.drop(columns=['audio_path'], errors='ignore'), width='stretch')

            # 7. ПЛЕЕР ПОД ТАБЛИЦЕЙ (Внешние датасеты)
            st.divider()
            st.subheader("🎧 Прослушать аудио (Экспериментально)")
            st.warning(
                "⚠️ Внимание: Воспроизведение аудио из внешних датасетов может работать нестабильно, в зависимости от формата хранения данных (байты, массивы или пути)."
            )

            if playable_items:
                # Формируем список: "Индекс (Имя файла)"
                options = [f"{idx} ({data['name']})" for idx, data in playable_items.items()]
                selected_opt = st.selectbox("Выберите запись для прослушивания:", options, index=0)

                if selected_opt:
                    # Извлекаем оригинальный индекс строки
                    selected_idx = int(selected_opt.split(' ')[0])
                    play_obj = playable_items[selected_idx]["obj"]

                    # Если это кортеж (numpy массив, частота)
                    if isinstance(play_obj, tuple):
                        st.audio(play_obj[0], sample_rate=play_obj[1])
                    else:
                        # Если это путь к файлу или байты
                        st.audio(play_obj)
            else:
                st.info(
                    "В этом датасете нет аудио, доступного для прямого прослушивания (возможно, пути указаны неверно или данные в неподдерживаемом формате)."
                )
