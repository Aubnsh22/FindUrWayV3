select skill_name, count(*) as job_count
from {{ ref('int_job_skills') }}
group by skill_name
