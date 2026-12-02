import sqlite3
import os

db_path = 'db.sqlite3'
if os.path.exists(db_path):
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute('PRAGMA table_info(products_product)')
    cols = [r[1] for r in cur.fetchall()]

    new_cols = [
        ('detail_banner', 'varchar(100) NULL'),
        ('bsti_document', 'varchar(100) NULL'),
        ('bsti_approval_status', "varchar(20) DEFAULT 'none'"),
        ('is_bsti_verified', 'bool DEFAULT 0'),
        ('is_paimart_verified', 'bool DEFAULT 0'),
    ]

    for col_name, col_type in new_cols:
        if col_name not in cols:
            try:
                cur.execute(f'ALTER TABLE products_product ADD COLUMN {col_name} {col_type}')
                print(f'Added {col_name} to products_product')
            except Exception as e:
                print(f'Error adding {col_name}:', e)
        else:
            print(f'Column {col_name} already exists.')

    cur.execute('PRAGMA table_info(accounts_account)')
    acc_cols = [r[1] for r in cur.fetchall()]
    if 'is_paimart_verified' not in acc_cols:
        try:
            cur.execute('ALTER TABLE accounts_account ADD COLUMN is_paimart_verified bool DEFAULT 0')
            print('Added is_paimart_verified to accounts_account')
        except Exception as e:
            print('Error adding is_paimart_verified to accounts_account:', e)
    else:
        print('Column is_paimart_verified already exists in accounts_account.')

    con.commit()
    con.close()
    print('SUCCESS: Database updated successfully!')
else:
    print('db.sqlite3 not found in current directory!')
