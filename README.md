# PostgreSQL-skillset-project

## Version 1.0

This is a small Tkinter app for browsing the PostgreSQL database. Tkinter is used to create a simple Database management tool.

The data is borrowed from the Northwind public database schema.

It connects to PostgreSQL, reads the live table and column metadata from `information_schema`, then lets a user choose any table in the selected schema and retrieve rows.

The purpose of this app is to practise the basic concepts of PostgreSQL in an application development environment simulating the real work environment.

## The PostgreSQL mechanisms trained in this project:
- Selecting a table/column from the database schema
- Using a where-clause with multiple conditions
- Using the ORDER BY operator to sort data
- Selecting and filtering records from a table to use them in the app

For simplicity, the DML operations are not used in this version of the app, but can be added in future versions.

## Tables read from the image

The diagram contains these tables:

`customers`, `employees`, `shippers`, `suppliers`, `products`, `orders`, `order_details`, `order_details_status`, `invoices`, `inventory_transactions`, `inventory_transaction_types`, `orders_status`, `orders_tax_status`, `purchase_orders`, `purchase_order_details`, `purchase_order_status`, `strings`.

## Setup

Open PowerShell in the project root folder

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the PostgreSQL driver:

```powershell
python -m pip install -r requirements.txt
```

Run the app:

```powershell
python app.py
```

If PowerShell says `python` is not recognized, install Python 3 from python.org and enable **Add python.exe to PATH** during installation, or run the same commands with your full Python executable path.

## Default connection values
These values need to be changed for your own PostgreSQL server configurations
- Host: `localhost`
- Port: `5432`
- Database: `postgres`
- User: `postgres`
- Schema: `public`

You can change all of these in the UI before pressing **Connect**. If your PostgreSQL account requires a password, type it into the password field.

## Notes

- The app only runs `SELECT` metadata and data queries.
- Identifiers are quoted, and table/column choices come from PostgreSQL metadata.
- Use **Limit** and **Offset** to page through larger tables.
- Use **Export CSV** after loading rows to save the current result set.

If the app says the PostgreSQL driver is missing, run `python -m pip install -r requirements.txt`.
Upon connection, it retrieves the schema from the connected PostgreSQL database. If it connects but finds no tables, try changing the schema from `public` to the schema where your Northwind tables were imported.