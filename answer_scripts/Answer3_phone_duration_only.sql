with support_report as (
SELECT
        strftime(i.interaction_start, '%Y-%m') as interaction_month
        ,cc.contact_center_name
        ,coalesce(sc.department, 'Unknown') as department
        ,count(i) as total_interactions
        ,countif(i.channel = 'phone') as total_calls
        ,sum(case when i.channel = 'phone' then i.call_duration_minutes end) as total_call_duration
    FROM
        interactions as i
    LEFT JOIN contact_centers cc on i.contact_center_id = cc.contact_center_id
    LEFT JOIN service_categories sc on i.category_id = sc.category_id
    GROUP BY interaction_month, cc.contact_center_name, sc.department
    ORDER BY interaction_month, contact_center_name, department
    )
    select 
    contact_center_name
    ,mean(total_call_duration) as avg_call_duration_minutes 
from support_report 
group by contact_center_name;