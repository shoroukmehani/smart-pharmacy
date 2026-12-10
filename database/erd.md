# Smart Pharmacy - ERD

```mermaid
erDiagram
    Suppliers |o--o{ Medicines : "supplier_id"
    Suppliers |o--o{ Purchase_Orders : "supplier_id"
    Purchase_Orders ||--o{ Purchase_Order_Items : "order_id"
    Medicines ||--o{ Purchase_Order_Items : "medicine_id"
    Medicines ||--o{ Medicine_Batches : "medicine_id"
    Purchase_Orders |o--o{ Medicine_Batches : "order_id"
    Sales ||--o{ Sale_Items : "sale_id"
    Medicines ||--o{ Sale_Items : "medicine_id"
    Medicine_Batches ||--o{ Sale_Items : "batch_id"
    Medicines ||--o{ Alerts : "medicine_id"
    Medicine_Batches |o--o{ Alerts : "batch_id"
    Suppliers {
        INTEGER supplier_id PK
        TEXT name UQ
        TEXT phone
        TEXT email
        TEXT address
        TEXT created_at
    }
    Medicines {
        INTEGER medicine_id PK
        TEXT name UQ
        TEXT generic_name
        TEXT category
        REAL unit_price
        INTEGER stock_minimum
        INTEGER stock_target
        INTEGER supplier_id FK
        INTEGER is_active
        TEXT created_at
    }
    Purchase_Orders {
        INTEGER order_id PK
        INTEGER supplier_id FK
        TEXT status
        TEXT notes
        TEXT created_at
        TEXT approved_at
        TEXT received_at
    }
    Purchase_Order_Items {
        INTEGER item_id PK
        INTEGER order_id FK
        INTEGER medicine_id FK
        INTEGER quantity
    }
    Medicine_Batches {
        INTEGER batch_id PK
        INTEGER medicine_id FK
        TEXT batch_number
        INTEGER quantity
        TEXT expiry_date
        TEXT received_date
        REAL purchase_price
        INTEGER order_id FK
    }
    Sales {
        INTEGER sale_id PK
        TEXT sale_date
        REAL total_amount
    }
    Sale_Items {
        INTEGER sale_item_id PK
        INTEGER sale_id FK
        INTEGER medicine_id FK
        INTEGER batch_id FK
        INTEGER quantity
        REAL unit_price
    }
    Alerts {
        INTEGER alert_id PK
        INTEGER medicine_id FK
        INTEGER batch_id FK
        TEXT alert_type
        TEXT level
        TEXT message
        TEXT status
        TEXT created_at
        TEXT closed_at
    }
```
