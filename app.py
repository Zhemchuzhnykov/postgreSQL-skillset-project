from __future__ import annotations

import csv
import getpass
import os
import threading
import tkinter as tk
from datetime import date, datetime
from decimal import Decimal
from tkinter import filedialog, messagebox, ttk

try:
    import psycopg
except ImportError:  # pragma: no cover - depends on local environment
    psycopg = None

try:
    import psycopg2
except ImportError:  # pragma: no cover - optional fallback
    psycopg2 = None


APP_TITLE = "Northwind PostgreSQL Data Browser"

IMAGE_TABLES = (
    "customers",
    "employees",
    "shippers",
    "suppliers",
    "products",
    "orders",
    "order_details",
    "order_details_status",
    "invoices",
    "inventory_transactions",
    "inventory_transaction_types",
    "orders_status",
    "orders_tax_status",
    "purchase_orders",
    "purchase_order_details",
    "purchase_order_status",
    "strings",
)

MISSING_DRIVER_MESSAGE = (
    "No PostgreSQL driver is installed. Run:\n\n"
    "python -m pip install -r requirements.txt"
)


def quote_ident(identifier: str) -> str:
    if not identifier:
        raise ValueError("SQL identifier cannot be empty.")
    return '"' + identifier.replace('"', '""') + '"'


def table_sql(schema: str, table: str) -> str:
    return f"{quote_ident(schema)}.{quote_ident(table)}"


def connect_database(config: dict[str, str]):
    driver = psycopg or psycopg2
    if driver is None:
        raise RuntimeError(MISSING_DRIVER_MESSAGE)

    kwargs = {
        "host": config["host"],
        "port": int(config["port"]),
        "dbname": config["database"],
        "user": config["user"],
        "connect_timeout": 8,
    }
    if config["password"]:
        kwargs["password"] = config["password"]

    conn = driver.connect(**kwargs)
    conn.autocommit = True

    with conn.cursor() as cur:
        cur.execute("SET default_transaction_read_only = on")

    return conn


def list_tables(conn, schema: str) -> list[tuple[str, str]]:
    query = """
        SELECT table_schema, table_name
        FROM information_schema.tables
        WHERE table_type = 'BASE TABLE'
          AND table_schema = %s
        ORDER BY table_name
    """
    with conn.cursor() as cur:
        cur.execute(query, (schema,))
        return [(row[0], row[1]) for row in cur.fetchall()]


def list_columns(conn, schema: str, table: str) -> list[str]:
    query = """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = %s
          AND table_name = %s
        ORDER BY ordinal_position
    """
    with conn.cursor() as cur:
        cur.execute(query, (schema, table))
        return [row[0] for row in cur.fetchall()]


def fetch_table_rows(
    conn,
    schema: str,
    table: str,
    columns: list[str],
    limit: int,
    offset: int,
    order_column: str,
    sort_direction: str,
    filter_column: str,
    filter_text: str,
) -> tuple[int, list[tuple]]:
    if not columns:
        raise ValueError(f"{schema}.{table} has no readable columns.")

    column_lookup = set(columns)
    where_sql = ""
    where_params: list[object] = []

    if filter_text:
        if filter_column not in column_lookup:
            raise ValueError("Choose a search column before entering search text.")
        where_sql = f" WHERE CAST({quote_ident(filter_column)} AS TEXT) ILIKE %s"
        where_params.append(f"%{filter_text}%")

    order_sql = ""
    if order_column:
        if order_column not in column_lookup:
            raise ValueError("The selected order column is not in this table.")
        direction = "DESC" if sort_direction.upper() == "DESC" else "ASC"
        order_sql = f" ORDER BY {quote_ident(order_column)} {direction}"

    select_columns = ", ".join(quote_ident(column) for column in columns)
    source = table_sql(schema, table)

    count_query = f"SELECT COUNT(*) FROM {source}{where_sql}"
    data_query = (
        f"SELECT {select_columns} FROM {source}{where_sql}"
        f"{order_sql} LIMIT %s OFFSET %s"
    )

    with conn.cursor() as cur:
        cur.execute(count_query, tuple(where_params))
        total = int(cur.fetchone()[0])

        cur.execute(data_query, tuple(where_params + [limit, offset]))
        rows = cur.fetchall()

    return total, rows


def display_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, memoryview):
        return f"<{value.nbytes} bytes>"
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


class NorthwindBrowser(ttk.Frame):
    def __init__(self, master: tk.Tk):
        super().__init__(master, padding=10)
        self.master = master
        self.conn = None
        self.tables: list[tuple[str, str]] = []
        self.table_lookup: dict[str, tuple[str, str]] = {}
        self.columns: list[str] = []
        self.current_rows: list[tuple] = []
        self.current_columns: list[str] = []
        self.busy = False

        self.host_var = tk.StringVar(value=os.getenv("PGHOST", "localhost"))
        self.port_var = tk.StringVar(value=os.getenv("PGPORT", "5432"))
        self.database_var = tk.StringVar(value=os.getenv("PGDATABASE", "postgres"))
        self.user_var = tk.StringVar(value=os.getenv("PGUSER", "postgres"))
        self.password_var = tk.StringVar(value=os.getenv("PGPASSWORD", ""))
        self.schema_var = tk.StringVar(value=os.getenv("PGSCHEMA", "public"))
        self.table_var = tk.StringVar()
        self.filter_column_var = tk.StringVar()
        self.filter_text_var = tk.StringVar()
        self.order_column_var = tk.StringVar()
        self.sort_direction_var = tk.StringVar(value="ASC")
        self.limit_var = tk.StringVar(value="500")
        self.offset_var = tk.StringVar(value="0")
        self.status_var = tk.StringVar(value=self.driver_status())

        self._build_ui()

    def _build_ui(self) -> None:
        self.master.title(APP_TITLE)
        self.master.geometry("1220x760")
        self.master.minsize(940, 580)
        self.grid(row=0, column=0, sticky="nsew")
        self.master.rowconfigure(0, weight=1)
        self.master.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.columnconfigure(0, weight=1)

        connection = ttk.LabelFrame(self, text="Connection", padding=10)
        connection.grid(row=0, column=0, sticky="ew")
        for column in range(8):
            connection.columnconfigure(column, weight=1)

        self._labeled_entry(connection, "Host", self.host_var, 0, 0)
        self._labeled_entry(connection, "Port", self.port_var, 0, 2, width=8)
        self._labeled_entry(connection, "Database", self.database_var, 0, 4)
        self._labeled_entry(connection, "Schema", self.schema_var, 0, 6)
        self._labeled_entry(connection, "User", self.user_var, 1, 0)
        self._labeled_entry(
            connection, "Password", self.password_var, 1, 2, show="*", width=18
        )

        self.connect_button = ttk.Button(
            connection, text="Connect", command=self.connect_clicked
        )
        self.connect_button.grid(row=1, column=4, sticky="ew", padx=(6, 4), pady=4)

        self.refresh_button = ttk.Button(
            connection, text="Refresh tables", command=self.refresh_tables_clicked
        )
        self.refresh_button.grid(row=1, column=5, sticky="ew", padx=4, pady=4)

        self.driver_label = ttk.Label(connection, text=self.driver_status(), anchor="e")
        self.driver_label.grid(row=1, column=6, columnspan=2, sticky="ew", padx=(8, 0))

        controls = ttk.LabelFrame(self, text="Browse", padding=10)
        controls.grid(row=1, column=0, sticky="ew", pady=(8, 8))
        for column in range(10):
            controls.columnconfigure(column, weight=1)

        ttk.Label(controls, text="Table").grid(row=0, column=0, sticky="w")
        self.table_combo = ttk.Combobox(
            controls,
            textvariable=self.table_var,
            state="readonly",
            width=32,
            values=[],
        )
        self.table_combo.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(0, 8))
        self.table_combo.bind("<<ComboboxSelected>>", self.table_selected)

        ttk.Label(controls, text="Search column").grid(row=0, column=2, sticky="w")
        self.filter_column_combo = ttk.Combobox(
            controls,
            textvariable=self.filter_column_var,
            state="readonly",
            values=[],
            width=18,
        )
        self.filter_column_combo.grid(row=1, column=2, sticky="ew", padx=(0, 8))

        ttk.Label(controls, text="Search text").grid(row=0, column=3, sticky="w")
        ttk.Entry(controls, textvariable=self.filter_text_var).grid(
            row=1, column=3, sticky="ew", padx=(0, 8)
        )

        ttk.Label(controls, text="Order by").grid(row=0, column=4, sticky="w")
        self.order_column_combo = ttk.Combobox(
            controls,
            textvariable=self.order_column_var,
            state="readonly",
            values=[],
            width=18,
        )
        self.order_column_combo.grid(row=1, column=4, sticky="ew", padx=(0, 8))

        ttk.Label(controls, text="Direction").grid(row=0, column=5, sticky="w")
        self.sort_combo = ttk.Combobox(
            controls,
            textvariable=self.sort_direction_var,
            state="readonly",
            values=("ASC", "DESC"),
            width=8,
        )
        self.sort_combo.grid(row=1, column=5, sticky="ew", padx=(0, 8))

        ttk.Label(controls, text="Limit").grid(row=0, column=6, sticky="w")
        tk.Spinbox(
            controls,
            textvariable=self.limit_var,
            from_=1,
            to=100000,
            increment=100,
            width=8,
        ).grid(row=1, column=6, sticky="ew", padx=(0, 8))

        ttk.Label(controls, text="Offset").grid(row=0, column=7, sticky="w")
        tk.Spinbox(
            controls,
            textvariable=self.offset_var,
            from_=0,
            to=100000000,
            increment=100,
            width=8,
        ).grid(row=1, column=7, sticky="ew", padx=(0, 8))

        self.load_button = ttk.Button(controls, text="Load rows", command=self.load_rows)
        self.load_button.grid(row=1, column=8, sticky="ew", padx=(0, 8))

        self.export_button = ttk.Button(
            controls, text="Export CSV", command=self.export_csv
        )
        self.export_button.grid(row=1, column=9, sticky="ew")

        grid_frame = ttk.Frame(self)
        grid_frame.grid(row=2, column=0, sticky="nsew")
        grid_frame.rowconfigure(0, weight=1)
        grid_frame.columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(grid_frame, show="headings")
        self.tree.grid(row=0, column=0, sticky="nsew")

        y_scroll = ttk.Scrollbar(grid_frame, orient="vertical", command=self.tree.yview)
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll = ttk.Scrollbar(
            grid_frame, orient="horizontal", command=self.tree.xview
        )
        x_scroll.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        status = ttk.Label(self, textvariable=self.status_var, anchor="w")
        status.grid(row=3, column=0, sticky="ew", pady=(8, 0))

        self.master.protocol("WM_DELETE_WINDOW", self.close)

    def _labeled_entry(
        self,
        parent: ttk.Frame,
        label: str,
        variable: tk.StringVar,
        row: int,
        column: int,
        width: int = 16,
        show: str | None = None,
    ) -> None:
        ttk.Label(parent, text=label).grid(
            row=row, column=column, sticky="w", padx=(0, 4), pady=4
        )
        ttk.Entry(parent, textvariable=variable, width=width, show=show).grid(
            row=row, column=column + 1, sticky="ew", padx=(0, 10), pady=4
        )

    def driver_status(self) -> str:
        if psycopg is not None:
            return "Driver: psycopg"
        if psycopg2 is not None:
            return "Driver: psycopg2"
        return "Driver missing"

    def collect_config(self) -> dict[str, str]:
        config = {
            "host": self.host_var.get().strip() or "localhost",
            "port": self.port_var.get().strip() or "5432",
            "database": self.database_var.get().strip() or "postgres",
            "user": self.user_var.get().strip() or getpass.getuser(),
            "password": self.password_var.get(),
            "schema": self.schema_var.get().strip() or "public",
        }
        int(config["port"])
        return config

    def set_busy(self, busy: bool, message: str | None = None) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for button in (
            self.connect_button,
            self.refresh_button,
            self.load_button,
            self.export_button,
        ):
            button.configure(state=state)
        if message:
            self.status_var.set(message)

    def run_task(self, message: str, work, done) -> None:
        if self.busy:
            return
        self.set_busy(True, message)

        def runner():
            try:
                result = work()
            except Exception as exc:  # pragma: no cover - UI path
                self.after(0, lambda exc=exc: self.task_failed(exc))
            else:
                self.after(0, lambda done=done, result=result: self.task_done(done, result))

        threading.Thread(target=runner, daemon=True).start()

    def task_failed(self, exc: Exception) -> None:
        self.set_busy(False, f"Error: {exc}")
        messagebox.showerror(APP_TITLE, str(exc))

    def task_done(self, done, result) -> None:
        self.set_busy(False)
        done(result)

    def connect_clicked(self) -> None:
        try:
            config = self.collect_config()
        except ValueError:
            messagebox.showerror(APP_TITLE, "Port must be a number.")
            return

        def work():
            conn = connect_database(config)
            tables = list_tables(conn, config["schema"])
            return conn, tables, config["schema"]

        def done(result) -> None:
            conn, tables, schema = result
            if self.conn is not None:
                self.conn.close()
            self.conn = conn
            self.populate_tables(tables)
            found = len({table for _, table in tables}.intersection(IMAGE_TABLES))
            self.status_var.set(
                f"Connected to {config['database']}. "
                f"Found {len(tables)} table(s) in schema {schema}; "
                f"{found} match the Northwind image."
            )
            if tables:
                self.load_columns()

        self.run_task("Connecting to PostgreSQL...", work, done)

    def refresh_tables_clicked(self) -> None:
        if self.conn is None:
            self.connect_clicked()
            return

        schema = self.schema_var.get().strip() or "public"

        def work():
            return list_tables(self.conn, schema)

        def done(tables) -> None:
            self.populate_tables(tables)
            self.status_var.set(f"Found {len(tables)} table(s) in schema {schema}.")
            if tables:
                self.load_columns()

        self.run_task("Refreshing table list...", work, done)

    def populate_tables(self, tables: list[tuple[str, str]]) -> None:
        self.tables = tables
        self.table_lookup = {f"{schema}.{table}": (schema, table) for schema, table in tables}
        labels = list(self.table_lookup)
        self.table_combo.configure(values=labels)
        if labels:
            self.table_var.set(labels[0])
        else:
            self.table_var.set("")
            self.columns = []
            self.update_column_controls([])
            self.clear_grid()

    def selected_table(self) -> tuple[str, str] | None:
        return self.table_lookup.get(self.table_var.get())

    def table_selected(self, _event=None) -> None:
        self.load_columns()

    def load_columns(self) -> None:
        selected = self.selected_table()
        if self.conn is None or selected is None:
            return
        schema, table = selected

        def work():
            return list_columns(self.conn, schema, table)

        def done(columns: list[str]) -> None:
            self.columns = columns
            self.update_column_controls(columns)
            self.clear_grid()
            self.status_var.set(f"Selected {schema}.{table} ({len(columns)} columns).")

        self.run_task(f"Reading columns for {schema}.{table}...", work, done)

    def update_column_controls(self, columns: list[str]) -> None:
        values = [""] + columns
        self.filter_column_combo.configure(values=values)
        self.order_column_combo.configure(values=values)
        self.filter_column_var.set("")

        preferred = ""
        for candidate in ("id", "order_id", "product_id", columns[0] if columns else ""):
            if candidate in columns:
                preferred = candidate
                break
        self.order_column_var.set(preferred)

    def read_paging(self) -> tuple[int, int]:
        try:
            limit = int(self.limit_var.get())
            offset = int(self.offset_var.get())
        except ValueError as exc:
            raise ValueError("Limit and offset must be numbers.") from exc
        if limit < 1:
            raise ValueError("Limit must be at least 1.")
        if offset < 0:
            raise ValueError("Offset cannot be negative.")
        return limit, offset

    def load_rows(self) -> None:
        selected = self.selected_table()
        if self.conn is None:
            messagebox.showinfo(APP_TITLE, "Connect to PostgreSQL first.")
            return
        if selected is None:
            messagebox.showinfo(APP_TITLE, "Choose a table first.")
            return

        try:
            limit, offset = self.read_paging()
        except ValueError as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return

        schema, table = selected
        filter_column = self.filter_column_var.get()
        filter_text = self.filter_text_var.get().strip()
        order_column = self.order_column_var.get()
        sort_direction = self.sort_direction_var.get()

        def work():
            columns = list_columns(self.conn, schema, table)
            total, rows = fetch_table_rows(
                self.conn,
                schema,
                table,
                columns,
                limit,
                offset,
                order_column,
                sort_direction,
                filter_column,
                filter_text,
            )
            return columns, total, rows

        def done(result) -> None:
            columns, total, rows = result
            self.columns = columns
            self.update_column_controls(columns)
            self.filter_column_var.set(filter_column if filter_column in columns else "")
            self.order_column_var.set(order_column if order_column in columns else "")
            self.show_rows(columns, rows)
            self.status_var.set(
                f"Loaded {len(rows)} row(s) from {schema}.{table}; "
                f"{total} matching row(s) total."
            )

        self.run_task(f"Loading rows from {schema}.{table}...", work, done)

    def clear_grid(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(columns=[])
        self.current_rows = []
        self.current_columns = []

    def show_rows(self, columns: list[str], rows: list[tuple]) -> None:
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(columns=columns)

        for column in columns:
            self.tree.heading(column, text=column)
            self.tree.column(column, width=max(110, min(240, len(column) * 12)))

        for row in rows:
            self.tree.insert("", "end", values=[display_value(value) for value in row])

        self.current_columns = columns
        self.current_rows = rows

    def export_csv(self) -> None:
        if not self.current_columns:
            messagebox.showinfo(APP_TITLE, "Load rows before exporting.")
            return

        selected = self.selected_table()
        default_name = "northwind_export.csv"
        if selected:
            default_name = f"{selected[1]}_export.csv"

        path = filedialog.asksaveasfilename(
            title="Export CSV",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not path:
            return

        with open(path, "w", newline="", encoding="utf-8-sig") as output:
            writer = csv.writer(output)
            writer.writerow(self.current_columns)
            for row in self.current_rows:
                writer.writerow([display_value(value) for value in row])

        self.status_var.set(f"Exported {len(self.current_rows)} row(s) to {path}.")

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
        self.master.destroy()


def main() -> None:
    root = tk.Tk()
    NorthwindBrowser(root)
    root.mainloop()


if __name__ == "__main__":
    main()
