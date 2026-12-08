With support_report as (
SELECT
        strftime(i.timestamp, '%Y-%m') as interaction_month
        ,cc.contact_center_name
        ,coalesce(sc.department, 'Unknown') as department
        ,count(i) as total_interactions
        ,countif(i.channel = 'phone') as total_calls
        ,sum(epoch(i.interaction_end - i.interaction_start))/60.0 as total_interaction_duration
    FROM
        warehouse.interactions as i
    LEFT JOIN warehouse.contact_centers cc on i.contact_center_id = cc.contact_center_id
    LEFT JOIN warehouse.service_categories sc on i.category_id = sc.category_id
    GROUP BY interaction_month, cc.contact_center_name, sc.department
    ORDER BY interaction_month, contact_center_name, department
    )
select 
    contact_center_name
    ,mean(total_interaction_duration) as avg_total_interaction_duration_minutes 
from support_report 
group by contact_center_name; 