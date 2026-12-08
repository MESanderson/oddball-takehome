"""Module for initializing duck db schema."""

# Schemas
AGENT_HISTORY_SCHEMA = """
CREATE OR REPLACE table agents_history (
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
CREATE OR REPLACE VIEW agents as (
    SELECT 
        agent_id
        ,full_name
        ,(case when contact_center_id in (select contact_center_id from contact_centers) 
            then contact_center_id else 'Unknown' 
        end) as contact_center_id
        ,hire_date
        ,(case when category_id in (select category_id from service_categories) 
            then category_id else 'Unknown' 
        end) as category_id
    from agents_history
    qualify row_number() over (partition by agent_id order by data_date desc, load_time desc) = 1
        and not is_deleted
    order by agent_id
)
"""

CONTACT_CENTER_HISTORY_SCHEMA = """
CREATE OR REPLACE table contact_centers_history (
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
CREATE OR REPLACE VIEW contact_centers as (
    SELECT 
        contact_center_id
        ,contact_center_name
        ,location
    from contact_centers_history
    qualify row_number() over (partition by contact_center_id order by data_date desc, load_time desc) = 1
        and not is_deleted
    order by contact_center_id
)
"""

SERVICE_CATEGORY_HISTORY_SCHEMA = """
CREATE OR REPLACE table service_categories_history (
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
CREATE OR REPLACE VIEW service_categories as (
    SELECT 
        category_id
        ,category_name
        ,department
    from service_categories_history
    qualify row_number() over (partition by category_id order by data_date desc, load_time desc) = 1
        and not is_deleted
    order by category_id
)
"""

INTERACTIONS_HISTORY_SCHEMA = """
CREATE OR REPLACE table interactions_history (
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
CREATE OR REPLACE VIEW interactions as (
    SELECT 
        interaction_id
        ,timestamp
        ,channel
        ,(case when category_id in (select category_id from service_categories) 
            then category_id else 'Unknown' 
        end) as category_id
        ,(case when agent_id in (select agent_id from agents) 
            then agent_id else 'Unknown' 
        end) as agent_id
        ,(case when contact_center_id in (select contact_center_id from contact_centers) 
            then contact_center_id else 'Unknown' 
        end) as contact_center_id
        ,interaction_start
        ,agent_resolution_timestamp
        ,interaction_end
        ,call_duration_minutes
        ,satisfaction_rating
        ,row_number() over (partition by interaction_id order by timestamp desc, load_time desc) as debug_rank
    from interactions_history
    qualify row_number() over (partition by interaction_id order by load_time desc) = 1
        and not is_deleted
    order by interaction_id
)
"""

REPORT_VIEW = """
CREATE OR REPLACE VIEW support_report as (
SELECT
        strftime(i.interaction_start, '%Y-%m') as interaction_month
        ,cc.contact_center_name
        ,coalesce(sc.department, 'Unknown') as department
        ,count(i) as total_interactions
        ,countif(i.channel = 'phone') as total_calls
        ,sum(i.call_duration_minutes) as total_call_duration
    FROM
        interactions as i
    LEFT JOIN contact_centers cc on i.contact_center_id = cc.contact_center_id
    LEFT JOIN service_categories sc on i.category_id = sc.category_id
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
