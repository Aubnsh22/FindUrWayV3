import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ExternalLink, MapPin, RefreshCw, Search, Send } from 'lucide-react'
import { useAuth } from '../lib/AuthContext.jsx'
import { resetAssistantConversation, searchAssistant } from '../services/api.js'

const examples = [
  'Find AI internships in Morocco',
  'Je cherche un stage PFE à Casablanca',
  'Bghit stage f data engineering f Casa',
]

function JobCard({ job }) {
  return (
    <article className="rounded-xl border border-black/10 bg-white p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="text-base font-semibold text-[#1A1E1A]">{job.title}</h3>
          <p className="mt-1 text-sm text-[#4A544C]">{job.company} · {job.source}</p>
        </div>
        <span className="shrink-0 rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-700">{job.relevance_score.toFixed(0)} relevance</span>
      </div>
      <p className="mt-2 flex items-center gap-1 text-sm text-[#4A544C]"><MapPin className="h-4 w-4" />{job.location}</p>
      <p className="mt-3 line-clamp-3 text-sm leading-6 text-[#4A544C]">{job.description || 'Description not supplied by the source.'}</p>
      <p className="mt-3 text-sm text-[#1A1E1A]">{job.explanation}</p>
      {job.matching_skills?.length > 0 && <p className="mt-2 text-xs text-emerald-800">In your saved profile: {job.matching_skills.join(', ')}</p>}
      {job.skills_not_seen_in_profile?.length > 0 && <p className="mt-1 text-xs text-amber-800">Mentioned by the job, not found in your saved profile: {job.skills_not_seen_in_profile.join(', ')}</p>}
      <div className="mt-4 flex items-center justify-between gap-3 text-xs text-[#58615A]">
        <span>{job.listing_status === 'active' ? 'Present in source feed' : job.listing_status === 'stale' ? 'Not seen in latest poll' : 'Current status unknown'}</span>
        {job.url && <a href={job.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-semibold text-blue-700 hover:underline">Open original listing <ExternalLink className="h-3 w-3" /></a>}
      </div>
    </article>
  )
}

function SuggestionCard({ job }) {
  return <article className="rounded-xl border border-amber-200 bg-amber-50/60 p-5">
    <p className="text-xs font-semibold uppercase tracking-wide text-amber-800">Broader suggestion</p>
    <h3 className="mt-2 font-semibold text-[#1A1E1A]">{job.title}</h3>
    <p className="mt-1 text-sm text-[#4A544C]">{job.company} · {job.location} · {job.source}</p>
    <p className="mt-2 text-sm text-amber-900">{job.reason}</p>
    {job.url && <a href={job.url} target="_blank" rel="noopener noreferrer" className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-blue-700 hover:underline">Open original listing <ExternalLink className="h-3 w-3" /></a>}
  </article>
}

export default function AssistantPage() {
  const { user, loading: authLoading } = useAuth()
  const [message, setMessage] = useState('')
  const [conversationId, setConversationId] = useState(null)
  const [turns, setTurns] = useState([])
  const [latest, setLatest] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [useProfile, setUseProfile] = useState(false)

  useEffect(() => {
    if (user?.id) setConversationId(sessionStorage.getItem(`findurway_search_${user.id}`))
  }, [user?.id])

  async function submit(nextMessage = message) {
    const text = nextMessage.trim()
    if (!text || busy) return
    setBusy(true)
    setError('')
    try {
      const result = await searchAssistant(text, {
        conversation_id: conversationId || undefined,
        use_latest_profile: useProfile,
        allow_external: true,
      })
      setConversationId(result.conversation_id)
      sessionStorage.setItem(`findurway_search_${user.id}`, result.conversation_id)
      setTurns(previous => [...previous, { user: text, answer: result.assistant_message }])
      setLatest(result)
      setMessage('')
    } catch (failure) {
      const detail = failure.response?.data?.detail
      setError(typeof detail === 'string' ? detail : 'Search is temporarily unavailable. Try again.')
    } finally {
      setBusy(false)
    }
  }

  async function reset() {
    if (conversationId) {
      try { await resetAssistantConversation(conversationId) } catch { /* expired sessions are already gone */ }
    }
    sessionStorage.removeItem(`findurway_search_${user.id}`)
    setConversationId(null)
    setTurns([])
    setLatest(null)
    setMessage('')
    setError('')
  }

  if (authLoading) return <div className="container-app pt-32 text-sm text-[#4A544C]">Loading…</div>
  if (!user) return (
    <div className="container-app mx-auto max-w-3xl pt-32 pb-20">
      <h1 className="text-3xl font-semibold text-[#1A1E1A]">Conversational job search</h1>
      <p className="mt-3 text-[#4A544C]">Sign in to keep your search preferences private across turns.</p>
      <Link to="/login" className="mt-6 inline-block rounded-lg bg-[#1A1E1A] px-5 py-3 text-sm font-semibold text-white">Sign in</Link>
    </div>
  )

  return (
    <div className="container-app mx-auto max-w-5xl pt-28 pb-20">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-blue-700">FindUrWayV3 search</p>
          <h1 className="mt-2 text-3xl font-semibold text-[#1A1E1A]">Explore opportunities in your own words</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[#4A544C]">Search public employer feeds and stored listings. Refine cities, internships and other preferences in follow-up messages.</p>
        </div>
        <button onClick={reset} className="inline-flex items-center gap-2 rounded-lg border border-black/10 bg-white px-3 py-2 text-sm text-[#4A544C] hover:bg-slate-50"><RefreshCw className="h-4 w-4" />New search</button>
      </div>

      <div className="mt-8 rounded-2xl border border-black/10 bg-white p-5">
        {turns.length === 0 ? (
          <div className="flex flex-wrap gap-2">
            {examples.map(example => <button key={example} onClick={() => submit(example)} className="rounded-full border border-slate-200 px-3 py-2 text-left text-sm text-[#4A544C] hover:border-blue-300 hover:text-blue-700">{example}</button>)}
          </div>
        ) : (
          <div className="max-h-72 space-y-4 overflow-y-auto">
            {turns.map((turn, index) => <div key={index} className="border-b border-black/5 pb-3">
              <p className="text-sm font-semibold text-[#1A1E1A]">{turn.user}</p>
              <p className="mt-1 text-sm text-[#4A544C]">{turn.answer}</p>
            </div>)}
          </div>
        )}
        <form onSubmit={event => { event.preventDefault(); submit() }} className="mt-5 flex gap-2">
          <label className="sr-only" htmlFor="assistant-search">Describe the opportunity you want</label>
          <input id="assistant-search" value={message} onChange={event => setMessage(event.target.value)} maxLength={1000}
            placeholder="Try: Only Casablanca and Rabat, exclude unpaid internships"
            className="min-w-0 flex-1 rounded-lg border border-slate-200 px-4 py-3 text-sm text-[#1A1E1A] focus:border-blue-500 focus:outline-none" />
          <button type="submit" disabled={busy || message.trim().length < 3} className="inline-flex items-center gap-2 rounded-lg bg-[#1A1E1A] px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"><Send className="h-4 w-4" />Search</button>
        </form>
        <label className="mt-3 flex items-center gap-2 text-xs text-[#4A544C]">
          <input type="checkbox" checked={useProfile} onChange={event => setUseProfile(event.target.checked)} />
          Use skills from my latest saved CV analysis
        </label>
        {busy && <p role="status" className="mt-3 flex items-center gap-2 text-sm text-blue-700"><Search className="h-4 w-4" />Checking stored jobs and permitted feeds if results are limited…</p>}
        {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
      </div>

      {latest && <section className="mt-8">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-semibold text-[#1A1E1A]">{latest.jobs.length} exact · {latest.broader_suggestions?.length || 0} nearby</h2>
          <span className="text-xs text-[#4A544C]">{latest.external_error ? 'Some permitted feeds were unavailable' : latest.external_searched ? 'Permitted feeds were consulted' : 'Answered from stored listings'}</span>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {latest.filters.cities.map(city => <span key={city} className="rounded-full bg-white px-3 py-1 text-xs text-[#4A544C]">{city}</span>)}
          {latest.filters.opportunity_type !== 'any' && <span className="rounded-full bg-white px-3 py-1 text-xs text-[#4A544C]">{latest.filters.opportunity_type}</span>}
          {latest.filters.pfe_only && <span className="rounded-full bg-white px-3 py-1 text-xs text-[#4A544C]">PFE only</span>}
          {latest.filters.paid_only && <span className="rounded-full bg-white px-3 py-1 text-xs text-[#4A544C]">Confirmed paid only</span>}
          {latest.filters.exclude_unpaid && <span className="rounded-full bg-white px-3 py-1 text-xs text-[#4A544C]">Known unpaid excluded</span>}
        </div>
        <div className="mt-5 grid gap-4 md:grid-cols-2">{latest.jobs.map(job => <JobCard key={job.job_id} job={job} />)}</div>
        {latest.jobs.length === 0 && <p className="mt-5 rounded-lg border border-black/10 bg-white p-5 text-sm text-[#4A544C]">No verified exact listing meets every current filter in the covered feeds. Nearby opportunities are shown separately below.</p>}
        {latest.broader_suggestions?.length > 0 && <div className="mt-7">
          <h3 className="text-lg font-semibold text-[#1A1E1A]">Nearby opportunities</h3>
          <p className="mt-1 text-sm text-[#4A544C]">These are real listings, but each card names a requested criterion that is not confirmed.</p>
          <div className="mt-4 grid gap-4 md:grid-cols-2">{latest.broader_suggestions.map(job => <SuggestionCard key={job.job_id} job={job} />)}</div>
        </div>}
        {latest.jobs.length === 0 && latest.search_links?.length > 0 && <div className="mt-5 flex flex-wrap gap-4 text-sm">
          {latest.search_links.map(link => <a key={link.source} href={link.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-blue-700 underline">Search {link.source} directly</a>)}
        </div>}
        <p className="mt-5 text-xs text-[#58615A]">Results reflect covered sources only. Unknown pay is never treated as confirmed paid. Relevance scores are search heuristics.</p>
      </section>}
    </div>
  )
}
