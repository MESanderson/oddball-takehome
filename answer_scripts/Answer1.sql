select 
    contact_center_name, 
    sum(total_interactions) as total_interactions 
from support_report 
group by contact_center_name;