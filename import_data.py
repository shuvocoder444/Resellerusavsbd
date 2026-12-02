import sqlite3
import os
import shutil
import datetime

SRC_DB = r'E:\ecom\db.sqlite38'
DEST_DB = r'E:\ecom\db.sqlite3'

def run_import():
    print(f"Starting import from {SRC_DB} into {DEST_DB}...")

    if not os.path.exists(SRC_DB):
        raise FileNotFoundError(f"Source DB {SRC_DB} not found!")
    if not os.path.exists(DEST_DB):
        raise FileNotFoundError(f"Destination DB {DEST_DB} not found!")

    # Backup destination DB before doing anything
    timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_path = f"{DEST_DB}.bak_{timestamp}"
    shutil.copyfile(DEST_DB, backup_path)
    print(f"Safety backup created at: {backup_path}")

    src_conn = sqlite3.connect(SRC_DB)
    src_cur = src_conn.cursor()

    dest_conn = sqlite3.connect(DEST_DB)
    dest_cur = dest_conn.cursor()

    # Disable foreign key checks during import
    dest_cur.execute("PRAGMA foreign_keys = OFF;")

    # Build ContentType mapping for django_admin_log
    src_cur.execute("SELECT id, app_label, model FROM django_content_type")
    src_ct_map = {r[0]: (r[1], r[2]) for r in src_cur.fetchall()}

    dest_cur.execute("SELECT id, app_label, model FROM django_content_type")
    dest_ct_lookup = {(r[1], r[2]): r[0] for r in dest_cur.fetchall()}

    # Product base prices for variants
    src_cur.execute("SELECT id, price FROM products_product")
    product_prices = dict(src_cur.fetchall())

    TABLES = [
        'accounts_account',
        'accounts_account_groups',
        'accounts_account_user_permissions',
        'accounts_phoneotp',
        'auth_group',
        'auth_group_permissions',
        'setting_sitesetting',
        'setting_attendencesetting',
        'setting_smslog',
        'front_pages_page',
        'front_pages_slider',
        'vendor_vendorstore',
        'products_attribute',
        'products_brand',
        'products_collection',
        'products_category',
        'products_category_filtering_attributes',
        'products_product',
        'products_productimage',
        'products_productvariant',
        'products_productreview',
        'products_wishlist',
        'orders_cart',
        'orders_cartitem',
        'orders_order',
        'orders_orderitem',
        'django_session',
        'django_admin_log',
    ]

    import_summary = {}

    for table in TABLES:
        # Check if table exists in dest and src
        dest_cur.execute(f"PRAGMA table_info(\"{table}\")")
        dest_cols_info = dest_cur.fetchall()
        if not dest_cols_info:
            print(f"Warning: Table {table} does not exist in destination! Skipping.")
            continue
        dest_cols = [r[1] for r in dest_cols_info]

        src_cur.execute(f"PRAGMA table_info(\"{table}\")")
        src_cols_info = src_cur.fetchall()
        if not src_cols_info:
            print(f"Warning: Table {table} does not exist in source! Skipping.")
            continue
        src_cols = [r[1] for r in src_cols_info]

        # Clear destination table
        dest_cur.execute(f"DELETE FROM \"{table}\"")

        if table == 'products_product':
            # Custom handling for products_product extra columns in dest
            common_cols = [c for c in dest_cols if c in src_cols]
            quoted_common_cols = [f'"{c}"' for c in common_cols]
            src_cur.execute(f"SELECT {', '.join(quoted_common_cols)} FROM \"{table}\"")
            rows = src_cur.fetchall()

            insert_cols = common_cols + ['is_bsti_verified', 'bsti_document', 'bsti_approval_status', 'is_paimart_verified']
            quoted_insert_cols = [f'"{c}"' for c in insert_cols]
            placeholders = ', '.join(['?'] * len(insert_cols))
            insert_sql = f"INSERT INTO \"{table}\" ({', '.join(quoted_insert_cols)}) VALUES ({placeholders})"

            new_rows = []
            for row in rows:
                new_rows.append(list(row) + [0, None, 'none', 0])

            dest_cur.executemany(insert_sql, new_rows)
            import_summary[table] = len(new_rows)

        elif table == 'products_productvariant':
            # Custom handling for products_productvariant
            # src columns: id, option_name, option_value, product_id, price, stock
            # dest columns: id, product_id, price, color_code, color_name, old_price, size, variant_image, variant_sku, stock
            src_cur.execute("SELECT id, option_name, option_value, product_id, price, stock FROM products_productvariant")
            rows = src_cur.fetchall()

            insert_sql = """
                INSERT INTO products_productvariant 
                (id, product_id, price, color_code, color_name, old_price, size, variant_image, variant_sku, stock)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            new_rows = []
            for r in rows:
                vid, opt_name, opt_val, pid, price, stock = r
                if not price or price == 0:
                    price = product_prices.get(pid, 0)
                color_name = opt_name if opt_name and opt_name != 'option_name' else None
                size = opt_val if opt_val and opt_val != 'option_value' else None
                variant_sku = f"SKU-VAR-{vid}"
                new_rows.append((vid, pid, price, None, color_name, None, size, None, variant_sku, stock))

            dest_cur.executemany(insert_sql, new_rows)
            import_summary[table] = len(new_rows)

        elif table == 'django_admin_log':
            # Remap content_type_id
            src_cur.execute("SELECT id, action_time, user_id, content_type_id, object_id, object_repr, action_flag, change_message FROM django_admin_log")
            rows = src_cur.fetchall()
            insert_sql = """
                INSERT INTO django_admin_log 
                (id, action_time, user_id, content_type_id, object_id, object_repr, action_flag, change_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
            new_rows = []
            for r in rows:
                log_id, act_time, uid, src_ct_id, obj_id, obj_repr, act_flag, chg_msg = r
                ct_pair = src_ct_map.get(src_ct_id)
                dest_ct_id = dest_ct_lookup.get(ct_pair) if ct_pair else None
                new_rows.append((log_id, act_time, uid, dest_ct_id, obj_id, obj_repr, act_flag, chg_msg))

            dest_cur.executemany(insert_sql, new_rows)
            import_summary[table] = len(new_rows)

        else:
            # Standard common columns transfer with quoted column names
            common_cols = [c for c in dest_cols if c in src_cols]
            quoted_common_cols = [f'"{c}"' for c in common_cols]
            src_cur.execute(f"SELECT {', '.join(quoted_common_cols)} FROM \"{table}\"")
            rows = src_cur.fetchall()
            placeholders = ', '.join(['?'] * len(common_cols))
            insert_sql = f"INSERT INTO \"{table}\" ({', '.join(quoted_common_cols)}) VALUES ({placeholders})"
            dest_cur.executemany(insert_sql, rows)
            import_summary[table] = len(rows)

    dest_conn.commit()

    # Re-enable foreign keys and verify integrity
    dest_cur.execute("PRAGMA foreign_keys = ON;")
    dest_cur.execute("PRAGMA foreign_key_check;")
    fk_violations = dest_cur.fetchall()

    if fk_violations:
        print("\nWARNING: Foreign key violations detected:")
        for v in fk_violations:
            print(f"  Violation: {v}")
    else:
        print("\n[SUCCESS] Foreign key check PASSED! 0 violations.")

    dest_conn.close()
    src_conn.close()

    print("\n=== IMPORT SUMMARY ===")
    for t, cnt in import_summary.items():
        print(f"  {t:<42}: {cnt:>5} rows imported")

    print("\nImport completed successfully!")

if __name__ == '__main__':
    run_import()
