# Schemas
AGENT_HISTORY_SCHEMA = """
CREATE OR REPLACE table warehouse.agents_history (
    agent_id            string,
    full_name           string,
    contact_center_id   string, 
    hire_date           date,
    category_id         string,
    is_deleted          boolean default false,
    file_source         string,
    data_date           date,
    load_time           timestamp default now()
)
"""

AGENT_VIEW = """
CREATE OR REPLACE VIEW warehouse.agents as (
    SELECT 
        agent_id
        ,full_name
        ,contact_center_id
        ,hire_date
        ,category_id
    from warehouse.agents_history
    qualify row_number() over (partition by agent_id order by data_date, load_time desc) = 1
        and not is_deleted
    order by agent_id
)
"""

CONTACT_CENTER_HISTORY_SCHEMA = """
CREATE OR REPLACE table warehouse.contact_centers_history (
    contact_center_id           string,
    contact_center_name         string,
    location                    string,
    is_deleted                  boolean default false,
    file_source                 string,
    data_date                   date,
    load_time                   timestamp default now()
)
"""

CONTACT_CENTER_VIEW = """
CREATE OR REPLACE VIEW warehouse.contact_centers as (
    SELECT 
        contact_center_id
        ,contact_center_name
        ,location
    from warehouse.contact_centers_history
    qualify row_number() over (partition by contact_center_id order by data_date, load_time desc) = 1
        and not is_deleted
    order by contact_center_id
)
"""

SERVICE_CATEGORY_HISTORY_SCHEMA = """
CREATE OR REPLACE table warehouse.service_categories_history (
    category_id            string,
    category_name          string,
    department             string,
    is_deleted              boolean default false,
    file_source             string,
    data_date               date,
    load_time               timestamp default now()
)   
"""

SERVICE_CATEGORY_VIEW = """
CREATE OR REPLACE VIEW warehouse.service_categories as (
    SELECT 
        category_id
        ,category_name
        ,department
    from warehouse.service_categories_history
    qualify row_number() over (partition by category_id order by data_date, load_time desc) = 1
        and not is_deleted
    order by category_id
)
"""

INTERACTIONS_HISTORY_SCHEMA = """
CREATE OR REPLACE table warehouse.interactions_history (
    interaction_id              string,
    timestamp                   TIMESTAMP,
    channel                     string,
    category_id                 string,    
    agent_id                    string,
    contact_center_id           string,
    interaction_start           TIMESTAMP,
    agent_resolution_timestamp  TIMESTAMP,
    interaction_end             TIMESTAMP,
    call_duration_minutes       DECIMAL(10,2),
    satisfaction_rating         INTEGER,
    is_deleted                  boolean default false,
    file_source                 string,
    data_date                   date,
    load_time                   timestamp default now()
)
"""

INTERACTIONS_VIEW = """
CREATE OR REPLACE VIEW warehouse.interactions as (
    SELECT 
        interaction_id
        ,timestamp
        ,channel
        ,category_id
        ,agent_id
        ,contact_center_id
        ,interaction_start
        ,agent_resolution_timestamp
        ,interaction_end
        ,call_duration_minutes
        ,satisfaction_rating
        ,row_number() over (partition by interaction_id order by data_date, load_time desc) as debug_rank
    from warehouse.interactions_history
    qualify row_number() over (partition by interaction_id order by load_time desc) = 1
        and not is_deleted
    order by interaction_id
)
"""

REPORT_VIEW = """
CREATE OR REPLACE VIEW support_report as (
SELECT
        strftime(i.timestamp, '%Y-%m') as interaction_month
        ,cc.contact_center_name
        ,coalesce(sc.department, 'Unknown') as department
        ,count(i) as total_interactions
        ,countif(i.channel = 'phone') as total_calls
        ,sum(i.call_duration_minutes) as total_call_duration
    FROM
        warehouse.interactions as i
    LEFT JOIN warehouse.contact_centers cc on i.contact_center_id = cc.contact_center_id
    LEFT JOIN warehouse.service_categories sc on i.category_id = sc.category_id
    GROUP BY interaction_month, cc.contact_center_name, sc.department
    ORDER BY interaction_month, contact_center_name, department
    );
    """


TABLE_LOAD_ORDER = ["service_categories", "contact_centers", "agents", "interactions"]

def create_tables(con):
    con.sql("create schema IF NOT EXISTS warehouse;")
    con.sql(SERVICE_CATEGORY_HISTORY_SCHEMA)
    con.sql(CONTACT_CENTER_HISTORY_SCHEMA)
    con.sql(AGENT_HISTORY_SCHEMA)
    con.sql(INTERACTIONS_HISTORY_SCHEMA)

def create_views(con):

    con.sql(SERVICE_CATEGORY_VIEW)
    con.sql(CONTACT_CENTER_VIEW)
    con.sql(AGENT_VIEW)
    con.sql(INTERACTIONS_VIEW)

    con.sql(REPORT_VIEW)

def setup_database(con):
    con.sql("BEGIN TRANSACTION;")
    
    create_tables(con)
    create_views(con)

    con.sql("COMMIT;")