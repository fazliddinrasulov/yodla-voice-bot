import psycopg

import config

_COLUMNS = [
    "id",
    "questionTextOz",
    "explanationOz",
    "imageUrl",
    "voiceUrl",
]


def _connect():
    return psycopg.connect(
        host=config.DB_HOST,
        port=config.DB_PORT,
        dbname=config.DB_NAME,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
    )


def _select_list() -> str:
    return ", ".join(f'"{c}"' for c in _COLUMNS)


def _row_to_dict(row) -> dict:
    return dict(zip(_COLUMNS, row))


def get_question_by_id(qid: int) -> dict | None:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            f'SELECT {_select_list()} FROM questions_new WHERE id = %s AND "isActive" = true',
            (qid,),
        )
        row = cur.fetchone()
    return _row_to_dict(row) if row else None


def get_next_question(after_id: int) -> dict | None:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            f'''
            SELECT {_select_list()}
            FROM questions_new
            WHERE "isActive" = true AND id > %s
            ORDER BY id ASC
            LIMIT 1
            ''',
            (after_id,),
        )
        row = cur.fetchone()
    return _row_to_dict(row) if row else None


def get_prev_question(before_id: int) -> dict | None:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            f'''
            SELECT {_select_list()}
            FROM questions_new
            WHERE "isActive" = true AND id < %s
            ORDER BY id DESC
            LIMIT 1
            ''',
            (before_id,),
        )
        row = cur.fetchone()
    return _row_to_dict(row) if row else None


def update_voice_url(question_id: int, url: str) -> None:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            'UPDATE questions_new SET "voiceUrl" = %s, "updatedAt" = NOW() WHERE id = %s',
            (url, question_id),
        )
        conn.commit()


def count_skipped() -> int:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            'SELECT COUNT(*) FROM questions_new WHERE "isActive" = true AND "voiceUrl" IS NULL'
        )
        return int(cur.fetchone()[0])


def list_skipped(offset: int, limit: int) -> list[tuple[int, str]]:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            '''
            SELECT id, "questionTextOz"
            FROM questions_new
            WHERE "isActive" = true AND "voiceUrl" IS NULL
            ORDER BY id ASC
            OFFSET %s LIMIT %s
            ''',
            (offset, limit),
        )
        return [(r[0], r[1] or "") for r in cur.fetchall()]
