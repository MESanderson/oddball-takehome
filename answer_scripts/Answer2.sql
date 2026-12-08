with month_counts as (
    select 
        strftime(strptime(interaction_month, '%Y-%m'), '%b') as interaction_month
        ,sum(total_interactions) as total_count 
        from support_report 
        group by interaction_month
    ) 
select * 
from month_counts 
order by total_count 
desc limit 1;