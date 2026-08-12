from typing import TypedDict, cast
from warnings import warn
from csv import writer,reader
import sqlite3 as sql3
from collections import defaultdict
from pprint import pprint

DELIMITER : str = ","

connection : sql3.Connection = sql3.connect(r"./scopus_analysis.db")
cursor : sql3.Cursor = connection.cursor()

# cursor.execute("""DROP VIEW IF EXISTS sources_best_quartile""")
# cursor.execute("""
#                CREATE VIEW IF NOT EXISTS sources_best_quartile AS
#                SELECT s.id, s.title, ss.rank, ss.issn, ss.sjr_best_quartile AS quartile FROM source AS s
#                JOIN scimago_sources AS ss
#                ON ss.title = s.title
#                WHERE sjr_best_quartile != "-"
#                """)

# cursor.execute("SELECT * FROM sources_best_quartile")

cursor.execute("""DROP VIEW IF EXISTS unified_names""")
cursor.execute("""CREATE VIEW unified_names AS 
               SELECT MAX(name) AS name,author_id 
               FROM authors_names 
               GROUP BY author_id""")

cursor.execute("""DROP VIEW IF EXISTS entry_best_quartile_score""")
cursor.execute("""
               CREATE VIEW IF NOT EXISTS entry_best_quartile_score AS
               SELECT e.eid, e.year, e.title, e.source_issn, e.abstract,
               COALESCE(s1.title, s2.title) AS source_title,
               COALESCE(s1.best_quartile, s2.best_quartile) AS quartile,
               CASE COALESCE(s1.best_quartile, s2.best_quartile)
                WHEN 'Q1' THEN 20.0
                WHEN 'Q2' THEN 15.0
                WHEN 'Q3' THEN 10.0
                WHEN 'Q4' THEN 5.0
                ELSE 2.5
               END AS score
               FROM entries AS e
               LEFT JOIN scimago_sources_compiled AS s1
                ON e.source_issn = s1.issn AND e.year = s1.year
               LEFT JOIN scimago_sources_compiled AS s2
                ON e.source_title = s2.title AND s1.issn IS NULL AND e.year = s2.year
               """)


cursor.execute("DROP VIEW IF EXISTS author_connections")
cursor.execute("""
                CREATE VIEW author_connections AS
                SELECT ae1.entry_id, ae1.author_id AS lecturer_id, a1.is_binus as lecturer_is_binus, ae2.author_id AS collaborator_id, a2.is_binus as collaborator_is_binus, a2.name AS affiliation_name, a2.country AS affiliation_country
                FROM authors_entries ae1
                JOIN authors_entries ae2
                ON ae1.entry_id = ae2.entry_id
                JOIN affiliations a1
                ON ae1.affiliation_id = a1.id
                JOIN affiliations a2
                ON ae2.affiliation_id = a2.id
               """)

cursor.execute("DROP VIEW IF EXISTS lecturer_connections")
cursor.execute("""
                CREATE VIEW lecturer_connections AS
                SELECT * FROM author_connections
                WHERE lecturer_is_binus = 1
                AND collaborator_is_binus = 0
                """)

connections : list[tuple[str, str]] = []
connections_affiliations : list[tuple[str,str]] = []
connections_countries : list[tuple[str,str]] = []

cursor.execute("SELECT lecturer_id, collaborator_id, COUNT(*) FROM lecturer_connections GROUP BY lecturer_id, collaborator_id")
for line in cursor:
    connections.append(tuple(line))

print(connections)

cursor.execute("SELECT lecturer_id, affiliation_name, COUNT(*) FROM lecturer_connections GROUP BY lecturer_id, affiliation_name")
for line in cursor:
    connections_affiliations.append(tuple(line))

print(connections_affiliations)

cursor.execute("SELECT lecturer_id, affiliation_country, COUNT(*) FROM lecturer_connections WHERE affiliation_country != 'id' GROUP BY lecturer_id, affiliation_country")
for line in cursor:
    connections_countries.append(tuple(line))

print(connections_countries)

cursor.execute("SELECT eid, quartile, score, year FROM entry_best_quartile_score WHERE quartile IS NOT NULL")

lecturer_score : dict[str,float] = defaultdict(float)
lecturer_quartile : dict[str,dict[str,int]] = defaultdict(lambda : defaultdict(int))
lecturer_position : dict[str,dict[str,int]] = defaultdict(lambda : defaultdict(int))
lecturer_year : dict[str,dict[str,int]] = defaultdict(lambda : defaultdict(int))


def to_weight(val : int) -> float:
    score = 0
    match val:
        case 1 : score = 25.0
        case 2 : score = 20.0
        case 3 : score = 15.0
        case 4 : score = 10.0
        case _ : score = max(11 - val, 0.5)
    return score

for line in cursor:
    eid, quartile, score, year, *_ = line
    
    inner_cursor = connection.cursor()
    inner_cursor.execute("""
                         SELECT lecturer_code, author_order FROM authors_entries ae
                         JOIN lecturers_authors la ON
                         la.author_id = ae.author_id
                         WHERE entry_id = ?""",(eid,))
    
    lecturers = inner_cursor.fetchall()
    
    weights = sum([to_weight(a[1]) for a in lecturers])
    for lecturer_code ,author_order in lecturers:
        lecturer_score[lecturer_code] += to_weight(author_order) * (score / max(weights,1))
        lecturer_quartile[lecturer_code][quartile] += 1
        lecturer_position[lecturer_code][f"p{11 if author_order > 10 else str(author_order)}"] += 1
        lecturer_year[lecturer_code][f"y{2019 if year < 2020 else year}"] += 1



cursor.execute("DROP TABLE IF EXISTS scopus_scores")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS scopus_scores(
               lecturer_code TEXT PRIMARY KEY,
               score REAL
               )
               """)

cursor.execute("DROP TABLE IF EXISTS scopus_positions")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS scopus_positions(
               lecturer_code TEXT PRIMARY KEY,
               p1 INTEGER DEFAULT 0,
               p2 INTEGER DEFAULT 0,
               p3 INTEGER DEFAULT 0,
               p4 INTEGER DEFAULT 0,
               p5 INTEGER DEFAULT 0,
               p6 INTEGER DEFAULT 0,
               p7 INTEGER DEFAULT 0,
               p8 INTEGER DEFAULT 0,
               p9 INTEGER DEFAULT 0,
               p10 INTEGER DEFAULT 0,
               p11 INTEGER DEFAULT 0 
               )
               """)
cursor.execute("DROP TABLE IF EXISTS scopus_years")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS scopus_years(
               lecturer_code TEXT PRIMARY KEY,
               y2019 INTEGER DEFAULT 0,
               y2020 INTEGER DEFAULT 0,
               y2021 INTEGER DEFAULT 0,
               y2022 INTEGER DEFAULT 0,
               y2023 INTEGER DEFAULT 0,
               y2024 INTEGER DEFAULT 0,
               y2025 INTEGER DEFAULT 0,
               y2026 INTEGER DEFAULT 0
               )
               """)

cursor.execute("DROP TABLE IF EXISTS scopus_quartiles")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS scopus_quartiles(
               lecturer_code TEXT PRIMARY KEY,
               Q1 INTEGER DEFAULT 0,
               Q2 INTEGER DEFAULT 0,
               Q3 INTEGER DEFAULT 0,
               Q4 INTEGER DEFAULT 0,
               other INTEGER DEFAULT 0
               )
               """)

cursor.execute("DROP VIEW IF EXISTS lecturer_codes")
cursor.execute("CREATE VIEW lecturer_codes AS SELECT MIN(lecturer_code) AS lecturer_code,author_id FROM lecturers_authors GROUP BY(lecturer_code)")

cursor.executemany("INSERT OR REPLACE INTO scopus_scores (lecturer_code, score) VALUES (?, ?)",lecturer_score.items())

for lecturer_code, data in lecturer_position.items():
    cursor.execute("INSERT OR IGNORE INTO scopus_positions (lecturer_code) VALUES (?)", (lecturer_code,))
    for position, value in data.items():
        print(lecturer_code,position,value)
        cursor.execute(f"""
                       UPDATE scopus_positions
                       SET {position} = ?
                       WHERE lecturer_code = ?
                       """, (value, lecturer_code))

for lecturer_code, data in lecturer_quartile.items():
    cursor.execute("INSERT OR IGNORE INTO scopus_quartiles (lecturer_code) values (?)", (lecturer_code,))
    for quartile, value in data.items():
        # print(lecturer_code,quartile,value)
        if quartile not in ("Q1","Q2","Q3","Q4"): quartile = "other"
        cursor.execute(f"""
                       UPDATE scopus_quartiles
                       SET {quartile} = ?
                       WHERE lecturer_code = ?
                       """, (value, lecturer_code))

for lecturer_code, data in lecturer_year.items():
    cursor.execute("INSERT OR IGNORE INTO scopus_years (lecturer_code) values (?)", (lecturer_code,))
    for year, value in data.items():
        cursor.execute(f"""
                       UPDATE scopus_years
                       SET {year} = ?
                       WHERE lecturer_code = ?
                       """, (value, lecturer_code))

connection.commit()



with open("binus_skor_scopus.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("""
                   SELECT bl.lecturer_code, bl.name,score, Q1, Q2, Q3, Q4, other, p1, p2, p3, p4, p5, p6, p7, p8, p9, p10, p11, y2019,y2020,y2021,y2022,y2023,y2024,y2025,y2026, faculty, field
                   FROM binus_lecturer bl
                   LEFT JOIN scopus_scores ss
                   ON bl.lecturer_code = ss.lecturer_code
                   LEFT JOIN scopus_positions sp
                   ON bl.lecturer_code = sp.lecturer_code
                   LEFT JOIN scopus_quartiles sq
                   ON bl.lecturer_code = sq.lecturer_code
                   LEFT JOIN scopus_years sy
                   ON bl.lecturer_code = sy.lecturer_code
                   """)
    csv_writer.writerow("Kode Dosen,Nama,Skor,Q1,Q2,Q3,Q4,-,P1,P2,P3,P4,P5,P6,P7,P8,P9,P10,P11,<2020,2020,2021,2022,2023,2024,2025,2026,Fakultas,Bidang Studi".split(","))
    csv_writer.writerows(cursor)

with open("binus_scopus_id.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("""
                   SELECT bl.lecturer_code, bl.name, al.author_id, an.name
                   FROM binus_lecturer bl
                   JOIN lecturers_authors al
                   ON bl.lecturer_code = al.lecturer_code
                   JOIN authors_names an
                   ON an.author_id = al.author_id
                   """)
    csv_writer.writerow("Kode Dosen,Nama Internal,Scopus Id,Nama Scopus".split(","))
    csv_writer.writerows(cursor)

with open("binus_connection.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    csv_writer.writerow("ID Dosen,ID Kolaborator,Jumlah".split(","))
    csv_writer.writerows(connections)

with open("binus_connection_affiliation.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    csv_writer.writerow("Nama Dosen,Afiliasi Kolaborator,Jumlah".split(","))
    csv_writer.writerows(connections_affiliations)

with open("binus_connection_country.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    csv_writer.writerow("Nama Dosen,Negara Kolaborator,Jumlah".split(","))
    csv_writer.writerows(connections_countries)


cursor.execute("""
                SELECT DISTINCT ae.author_id 
                FROM authors_entries ae
                JOIN affiliations a
                ON ae.affiliation_id = a.id
                GROUP BY ae.author_id
                HAVING MAX(a.is_binus) = 0
                """)
values : list[tuple[str,str]] = []
for idx,line in enumerate(cursor,1):
    values.append((f"N{idx:06}",line[0]))
    
cursor.execute("""
                CREATE TEMP TABLE non_lecturer_codes(
                author_id TEXT PRIMARY KEY, 
                non_lecturer_code TEXT
                )""")

cursor.executemany("INSERT INTO non_lecturer_codes (non_lecturer_code,author_id) VALUES (?, ?)",
                    values)

with open("final_unified_codes.csv", "w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("""
                   SELECT un.author_id, un.name, lc.lecturer_code, nlc.non_lecturer_code
                   FROM unified_names un
                   LEFT JOIN lecturer_codes lc
                   ON un.author_id = lc.author_id
                   LEFT JOIN non_lecturer_codes nlc
                   ON un.author_id = nlc.author_id
                   """)
    csv_writer.writerow("Scopus Id,Nama Author,Kode Binus,Kode Non-Binus".split(","))
    csv_writer.writerows(cursor)

with open("final_papers.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("""
                   SELECT e.eid, e.title, e.year, GROUP_CONCAT(un.name || '(' || ae.author_id || ')'),GROUP_CONCAT(COALESCE(lc.lecturer_code, nlc.non_lecturer_code, 'D????')),e.quartile, e.source_issn, e.source_title, e.abstract
                   FROM entry_best_quartile_score e
                   JOIN authors_entries ae
                   ON e.eid = ae.entry_id
                   JOIN unified_names un
                   ON ae.author_id = un.author_id
                   LEFT JOIN lecturer_codes lc
                   ON ae.author_id = lc.author_id
                   LEFT JOIN non_lecturer_codes nlc
                   ON ae.author_id = nlc.author_id
                   GROUP BY e.eid
                   ORDER BY e.eid, ae.author_order
                   """)
    csv_writer.writerow("EID,Judul,Tahun,Full Author,ID Author,Quartile,ISSN Sumber,Nama Sumber,Abstrak".split(","))
    csv_writer.writerows(cursor)

with open("final_sources.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("SELECT issn, title, rank, sjr_best_quartile FROM scimago_sources")
    csv_writer.writerow("ISSN,Nama Sumber,Rank,Kuartil".split(","))
    csv_writer.writerows(cursor)

with open("final_names.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("SELECT * FROM unified_names")
    csv_writer.writerow("Nama,Scopus Id".split(","))
    csv_writer.writerows(cursor)

with open("final_lecturers.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("""SELECT bl.lecturer_code, MAX(name), faculty, field, GROUP_CONCAT(la.author_id) 
                   FROM binus_lecturer bl 
                   LEFT JOIN lecturers_authors la 
                   ON bl.lecturer_code = la.lecturer_code
                   GROUP BY bl.lecturer_code""")
    csv_writer.writerow("Kode Dosen,Nama,Fakultas,Bidang,Scopus ID".split(","))
    csv_writer.writerows(cursor)

with open("final_affiliation.csv","w",encoding="utf-8-sig",newline="") as f:
    csv_writer = writer(f)
    cursor.execute("""
                   SELECT un.author_id, un.name, a.name, a.country
                   FROM unified_names un
                   JOIN authors_entries ae
                   ON un.author_id = ae.author_id
                   JOIN entries e
                   ON ae.entry_id = e.eid
                   JOIN affiliations a
                   ON ae.affiliation_id = a.id
                   GROUP BY un.author_id
                   ORDER BY e.year DESC
                   """)
    csv_writer.writerow("Scopus ID,Nama,Affiliasi,Negara".split(","))
    csv_writer.writerows(cursor)