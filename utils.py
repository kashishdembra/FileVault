import csv

def load_categories(csv_path):
    ext_map = {}
    icon_map = {}

    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)

            for row in reader:
                cat = row["category"].strip()
                ext = row["extension"].strip().lower()
                icon = row["icon"].strip()

                if not ext.startswith("."):
                    ext = "." + ext

                ext_map[ext] = cat
                icon_map[cat] = icon

    except Exception as e:
        print("CSV load error:", e)

    return ext_map, icon_map
