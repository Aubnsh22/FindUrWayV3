select job_id
from {{ ref('stg_jobs') }}
where is_demo = true or listing_status = 'expired'
