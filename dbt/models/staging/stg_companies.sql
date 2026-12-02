select company, count(*) as listing_count
from {{ ref('stg_jobs') }}
group by company
