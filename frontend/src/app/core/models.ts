// API contract types (mirror the FastAPI schemas).

export interface SalesProfile {
  id: string;
  profile_url: string;
  name: string;
  topic: string;
  active: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
  last_run_at: string | null;
}

export interface LeadSummary {
  id: string;
  full_name: string;
  linkedin_url: string | null;
  headline: string | null;
  company: string | null;
  location: string | null;
  status: string;
  pipeline_stage: string;
  relevant: boolean | null;
  relevance_reason: string | null;
  sentiment: string | null;
  score: number | null;
  score_band: string | null;
  tags: string[];
  sales_profile_id: string | null;
  created_at: string;
  updated_at: string;
  last_activity_at: string | null;
}

export interface LeadEnrichment {
  email: string | null;
  phone: string | null;
  company: string | null;
  company_domain: string | null;
  company_size: string | null;
  industry: string | null;
  seniority: string | null;
  country: string | null;
  source: string;
  confidence: number;
  completeness: number;
}

export interface LeadScore {
  value: number;
  band: string;
  breakdown: Record<string, number>;
  rationale: string;
  model: string;
}

export interface Draft {
  id: string;
  lead_id: string;
  channel: string;
  status: string;
  content: string;
  rationale: string;
  created_by: string;
  created_at: string;
  updated_at: string;
  approved_at: string | null;
  sent_at: string | null;
}

export interface TimelineItem {
  direction: string;
  author: string;
  content: string;
  created_at: string;
  draft_id: string | null;
}

/** One marker on a participant's lane; `ends_at` turns it into a segment. */
export interface TimelineEvent {
  at: string;
  ends_at: string | null;
  kind: string; // discovery | import | enrichment | scoring | draft | approval | rejection | sent | message_in | message_out | note | summary
  label: string;
  detail: string;
  channel: string | null;
  status: string | null;
  draft_id: string | null;
  duration_seconds: number | null;
}

export interface TimelineParticipant {
  key: string;
  name: string;
  role: string; // agent | human | contact | system
  first_at: string | null;
  last_at: string | null;
  events: TimelineEvent[];
}

/** The same facts as `timeline`, regrouped by who acted (Genesys-style lanes). */
export interface InteractionTimeline {
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  event_count: number;
  participants: TimelineParticipant[];
}

export interface LeadDetail extends LeadSummary {
  enrichment: LeadEnrichment | null;
  score_detail: LeadScore | null;
  drafts: Draft[];
  timeline: TimelineItem[];
  interaction_timeline: InteractionTimeline;
}

export interface NodeState {
  name: string;
  status: string;
  message: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface AgentRun {
  id: string;
  workflow: string;
  trigger: string;
  status: string;
  params: Record<string, unknown>;
  stats: Record<string, number | undefined>;
  nodes: NodeState[];
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_seconds: number | null;
}

export interface KnowledgeDoc {
  id: string;
  title: string;
  doc_type: string;
  source: string | null;
  chunk_count: number;
  content_preview: string;
  created_at: string;
}

/** One document with its full text (GET /knowledge/:id). */
export interface KnowledgeDocDetail extends KnowledgeDoc {
  content: string;
}

/** Result of re-embedding the whole base (POST /knowledge/reindex). */
export interface KnowledgeReindexResult {
  documents: number;
  chunks: number;
  failed: number;
}

export interface KnowledgeHit {
  content: string;
  score: number;
  document_id: string | null;
  title: string | null;
  doc_type: string | null;
}

export interface KnowledgeSearchResult {
  query: string;
  hits: KnowledgeHit[];
}

export interface ProspectHit {
  name: string;
  title: string | null;
  company: string | null;
  location: string | null;
  linkedin_url: string | null;
  email: string | null;
  seniority: string | null;
}

export interface ProspectSearchResult {
  hits: ProspectHit[];
  total: number;
  page: number;
  provider: string;
  error: string | null;
}

export interface CompanyDiscoverResult {
  domain: string;
  provider: string;
  found: number;
  created: number;
  skipped: number;
  error: string | null;
  employees: ProspectHit[];
}

export interface KeyContact {
  name: string;
  title: string | null;
  linkedin_url: string | null;
  email: string | null;
  seniority: string | null;
}

export interface FundingEvent {
  date: string | null;
  type: string | null;
  amount: string | null;
  currency: string | null;
  investors: string | null;
  news_url: string | null;
}

export interface TechItem {
  name: string;
  category: string | null;
}

/** Financial/profile detail filled by the company enrichment. */
export interface Firmographics {
  // Razón social legal (registro) vs. nombre comercial (marca) resueltos al
  // promover una empresa del catálogo SuperCías.
  razon_social?: string | null;
  commercial_name?: string | null;
  description?: string | null;
  location?: string | null;
  phone?: string | null;
  website_url?: string | null;
  linkedin_url?: string | null;
  logo_url?: string | null;
  total_funding?: string | null;
  latest_funding_stage?: string | null;
  latest_funding_date?: string | null;
  funding_events?: FundingEvent[];
  publicly_traded_symbol?: string | null;
  market_cap?: string | null;
  keywords?: string[];
  revenue_notes?: string | null;
  confidence?: number;
  // Deeper Apollo data
  technologies?: TechItem[];
  departments?: Record<string, number>;
  secondary_industries?: string[];
  social?: Record<string, string>;
  industry_codes?: { sic?: string[]; naics?: string[] };
  alexa_ranking?: number | null;
  // Buzones que la propia empresa publica en su web (contacto/nosotros),
  // extraídos por "Traer contactos": correos de la empresa, no personas.
  site_emails?: { email: string; source_url: string }[];
}

export interface TargetCompany {
  id: string;
  domain: string;
  name: string;
  industry: string | null;
  size: string | null;
  technologies: string[];
  tech_category: string; // target | competitor | none | error | unknown
  tech_verdict: string;
  qualification_score: number;
  status: string; // qualified | review | disqualified
  source_filter: string | null;
  research_summary: string | null;
  fit_reason: string | null;
  suggested_approach: string | null;
  fit_score: number | null;
  researched_at: string | null;
  research_evidence: EvidenceSource[];
  evidence_collected_at: string | null;
  employee_count: number | null;
  annual_revenue: string | null;
  founded_year: number | null;
  firmographics: Firmographics;
  enriched_at: string | null;
  enrichment_source: string | null; // apollo | ai_estimate | mock
  account_score: number | null;
  account_band: string | null; // A+ | A | B | C
  account_breakdown: Record<string, number>;
  pain_hypothesis: string | null;
  value_hypothesis: string | null;
  discovery_questions: string[];
  brief_generated_at: string | null;
  outreach: AccountOutreachData;
  outreach_generated_at: string | null;
  buy_signals: BuySignal[];
  signal_score: number | null;
  signals_summary: string | null;
  signals_checked_at: string | null;
  last_band: string | null;
  prepared_at: string | null;
  // "Ya la contacté": con fecha, la cuenta sale de la rotación de prospección
  // (no aparece en prioridades ni la retrabaja el pipeline).
  contacted_at: string | null;
  contact_channel: string | null; // email | linkedin | whatsapp | llamada | reunion | otro
  contact_note: string | null;
  /** Cliente actual: con fecha, ninguna búsqueda la devuelve como prospecto. */
  client_since?: string | null;
  is_client?: boolean;
  people_count: number;
  contact_count: number;
  key_contacts: KeyContact[];
  // Proceso comercial: etapa de la cuenta (clave del catálogo, ver core/sales.ts).
  sales_stage: string;
  stage_changed_at: string | null;
  lost_reason: string;
  discovered_at: string;
  updated_at: string;
}

export interface BuySignal {
  category: string; // contratacion | expansion | transformacion | crecimiento | problema
  description: string;
  strength: string; // alta | media | baja
  source: string | null;
}

export interface EvidenceSource {
  url: string;
  title: string | null;
  source: string; // site (company's own pages) | web (search result)
  snippet: string;
}

export interface ResearchTotals {
  companies: number;
  researched: number;
  pending: number;
  with_evidence: number;
  evidence_pages: number;
  evidence_site: number;
  evidence_web: number;
  avg_fit_score: number | null;
  fit_high: number;
  fit_mid: number;
  fit_low: number;
  with_signals: number;
  signals_total: number;
  by_status: Record<string, number>;
}

export interface ResearchedCompany {
  id: string;
  name: string;
  domain: string;
  status: string;
  industry: string | null;
  fit_score: number | null;
  account_score: number | null;
  account_band: string | null;
  researched_at: string | null;
  evidence_collected_at: string | null;
  summary: string | null;
  fit_reason: string | null;
  suggested_approach: string | null;
  evidence: EvidenceSource[];
  evidence_site: number;
  evidence_web: number;
  signal_score: number | null;
  signals_summary: string | null;
  buy_signals_count: number;
}

export interface ResearchDashboard {
  generated_at: string;
  totals: ResearchTotals;
  recent: ResearchedCompany[];
}

export interface EmploymentItem {
  company: string | null;
  title: string | null;
  start: string | null;
  end: string | null;
  current: boolean;
}

export interface CompanyPerson {
  id: string;
  name: string;
  title: string | null;
  seniority: string | null;
  department: string | null;
  location: string | null;
  email: string | null;
  phone: string | null;
  linkedin_url: string | null;
  photo_url: string | null;
  headline: string | null;
  functions: string[];
  employment_history: EmploymentItem[];
  twitter_url: string | null;
  github_url: string | null;
  email_status: string | null;
  // Provenance decides whether a salesperson may act on this row: `mock` rows
  // are invented by the demo generator (no APOLLO_API_KEY) and must never be
  // contacted, while `supercias` comes from the official Ecuadorian registry.
  source: string; // apollo | pipeline | supercias | web | mock
}

export interface CompanyPeople {
  items: CompanyPerson[];
  total: number;
  enriched_at: string | null;
  enrichment_source: string | null;
}

export interface CompanyContact {
  person_id: string | null;
  name: string;
  title: string | null;
  seniority: string | null;
  headline: string | null;
  email: string | null;
  phone: string | null;
  // Central telefónica de la empresa (SuperCías / proveedor). Va aparte de
  // `phone` a propósito: sirve para llegar a la persona ("llame y pregunte
  // por…") pero NO es su línea directa.
  company_phone: string | null;
  linkedin_url: string | null;
  // Mirrors the roster person's provenance (the backend copies `person.source`
  // straight through), so a contact can be `mock` — an invented name with a
  // plausible-looking address. Null only for legacy rows with no recorded origin.
  source: string | null; // apollo | pipeline | supercias | web | mock
  lead_id: string | null;
  lead_status: string | null;
  lead_score: number | null;
}

export interface BringContactsResult {
  roster: number;
  decision_makers: number;
  targeted: number;
  enriched: number;
  message: string;
}

export interface CompanyEnrichResult {
  company: TargetCompany;
  people_count: number;
  provider: string;
  profile_updated: boolean;
  error: string | null;
}

export interface ProspectFromRegistryResult {
  needs_domain: boolean;
  domain: string | null;
  employees_found: number;
  company: TargetCompany | null;
  message: string;
  commercial_name: string | null;
  suggested_domain: string | null;
}

export interface WeeklyDigestItem {
  company: TargetCompany;
  new_this_week: boolean;
  band_up: boolean;
  decision_makers: number;
}

export interface BandUpgrade {
  company_id: string;
  name: string;
  from_band: string;
  to_band: string;
}

export interface DiscoverSummary {
  discovered: number;
  names: string[];
  message: string;
}

export interface PrepareSummary {
  considered: number;
  briefs_generated: number;
  upgrades: BandUpgrade[];
}

/** Resultado de marcar/desmarcar empresas como ya contactadas. */
export interface MarkContactedResult {
  updated: number;
  skipped: number;
  message: string;
  companies: TargetCompany[];
}

export interface WeeklyDigest {
  generated_at: string;
  totals: Record<string, number>;
  items: WeeklyDigestItem[];
}

// --- Ecuador company registry (SuperCías open data) ---
export interface EcCompany {
  id: string;
  ruc: string;
  name: string;
  expediente: string | null;
  company_type: string | null;
  province: string | null;
  ciiu_code: string | null;
  ciiu_section: string | null;
  activity: string | null;
  fiscal_year: number | null;
  revenue: number | null;
  total_income: number | null;
  assets: number | null;
  equity: number | null;
  net_profit: number | null;
  employees: number | null;
  has_financials: boolean;
  // SuperCías directory contact fields — optional so payloads emitted before
  // the directory join (or cached responses) still type-check.
  phone?: string | null; // E.164 ("+5932…") when normalisable
  legal_status?: string | null; // SITUACIÓN LEGAL (ACTIVA, DISOLUC.…)
  legal_rep_name?: string | null;
  legal_rep_title?: string | null;
  // true = the legal representative is another company, not a person.
  legal_rep_is_company?: boolean | null;
  city?: string | null;
  // Detail-only fields served by GET /ec-companies/{ruc} — optional because
  // list/chat payloads (and older backends) omit them.
  canton?: string | null;
  address?: string | null;
  subscribed_capital?: number | null;
  incorporation_date?: string | null; // ISO date (YYYY-MM-DD) from the registry
  last_balance_year?: number | null; // last fiscal year with a filed balance
  directory_updated_at?: string | null; // freshness of the SuperCías directory row
  // Probabilidad (0-100) de que necesite un contact center tipo Genesys.
  genesys_score: number;
  genesys_tier: string; // alto | medio | bajo
  genesys_sector: string;
  genesys_reason: string;
  // --- Iteración 1 del descubrimiento (todos opcionales: un backend anterior no los envía) ---
  commercial_name?: string | null; // nombre comercial, si el registro lo tiene
  country?: string | null; // EC | PE
  currency?: string | null;
  tax_status?: string | null; // situación tributaria (SRI/SUNAT), distinta de legal_status
  website?: string | null;
  best_product?: ProductScoreBrief | null;
  product_score?: ProductScoreBrief | null; // solo si hay un producto activo
  // Solo en el detalle: oportunidades por producto, de mayor a menor prioridad.
  opportunities?: ProductScore[] | null;
}

export interface EcCompaniesResult {
  items: EcCompany[];
  total: number;
  offset?: number;
  limit?: number;
}

// --- Catálogo de productos SETEINFO (GET /products) ---
export interface ProductUseCase {
  key: string;
  name: string;
  description?: string;
}

export interface ProductInfo {
  key: string;
  name: string;
  description?: string;
  use_cases?: ProductUseCase[];
  departments?: string[];
  titles?: string[];
}

export interface ProductCatalog {
  version?: string;
  products: ProductInfo[];
}

export type Tier = 'alta' | 'media' | 'baja';

export interface ProductScoreBrief {
  product_key: string;
  product_name: string;
  affinity: number;
  priority: number;
  tier: Tier;
  confidence: Tier;
}

export interface ScoreFactor {
  label: string;
  detail: string;
  points: number;
}

export interface ProductScore extends ProductScoreBrief {
  economic_capacity?: number | null;
  contactability?: number | null;
  data_quality?: number | null;
  factors?: ScoreFactor[];
  available?: string[];
  missing?: string[];
  needs_validation?: string[];
  suggested_titles?: string[];
  model_version?: string;
  disclaimer?: string;
}

// --- Estado de la búsqueda y parche (POST /ec-companies/chat) ---
export type FilterOrigin = 'user' | 'inherited' | 'default';

export interface EcStateFilter {
  field: string;
  label: string;
  value: string | number | boolean | null;
  origin: FilterOrigin;
  removable: boolean;
}

export interface EcChatState {
  objective?: string | null;
  product?: string | null;
  use_case?: string | null;
  countries?: string[];
  filters?: EcStateFilter[];
  order_by?: string | null;
  result_set_id?: string | null;
  selected?: string[];
  excluded?: string[];
}

export interface EcChatContext {
  countries?: string[];
  product?: string | null;
}

export interface EcChatPatch {
  set?: Record<string, string | number | boolean>;
  remove?: string[];
  select?: string[];
  deselect?: string[];
  offset?: number;
}

export interface EcAppliedFilter {
  q: string | null;
  // Búsqueda por sector (código CIIU): etiqueta del chip y, si SuperCías no
  // registra ese sector (bancos, cooperativas), el aviso que hay que mostrar.
  sector?: string | null;
  sector_label?: string | null;
  coverage_note?: string | null;
  province: string | null;
  min_revenue: number | null;
  max_revenue: number | null;
  min_employees: number | null;
  max_employees: number | null;
  order_by: string;
  // Directory-era filters — optional: older backends omit them entirely.
  legal_status?: string | null;
  has_phone?: boolean | null;
  city?: string | null;
  // true = the backend dropped companies in dissolution/liquidation.
  exclude_defunct?: boolean | null;
}

export interface EcInsightBucket {
  label: string;
  count: number;
}

/** Agregados de TODAS las coincidencias de una tarea (no solo de las 20
 * filas mostradas): lo que el chat usa para informar, no solo para listar. */
export interface EcChatInsight {
  total: number;
  with_phone: number;
  with_financials: number;
  high_fit: number;
  revenue_total?: number | null;
  employees_total?: number | null;
  with_employees: number;
  by_province: EcInsightBucket[];
  by_activity: EcInsightBucket[];
  // Iteración 1 (opcionales): por país, afinidad alta del producto activo y
  // responsables identificados (null = aún no disponible; nunca se muestra como 0).
  by_country?: [string, number][];
  high_affinity?: number | null;
  with_people?: number | null;
}

/** Ficha de venta de una empresa del registro (POST /ec-companies/{ruc}/sales-intel). */
export interface SalesIntelFinding {
  // plataforma | canales | operacion | decisores | quejas | vacantes | noticias
  topic: string;
  finding: string;
  // alta | media | baja
  confidence: string;
  source: string | null;
}

export interface SalesIntelSignal {
  category: string;
  description: string;
  strength: string;
  source: string | null;
}

export interface SalesIntelContact {
  name: string;
  title: string | null;
  email: string | null;
  phone: string | null;
  linkedin_url: string | null;
  source: string | null;
}

export interface SalesIntelEvidence {
  url: string;
  title: string | null;
  source: string;
  snippet: string;
}

export interface SalesIntel {
  // needs_domain: no se pudo confirmar el sitio oficial; hay que pedirlo.
  status: 'ok' | 'needs_domain';
  message: string;
  suggested_domain: string | null;
  commercial_name: string | null;
  ruc: string;
  // Ficha completa de la cuenta: /companies/{company_id}.
  company_id: string | null;
  name: string | null;
  domain: string | null;
  // A+ | A | B | C
  account_band: string | null;
  summary: string;
  fit_score: number | null;
  fit_reason: string;
  suggested_approach: string;
  pain_hypothesis: string;
  value_hypothesis: string;
  discovery_questions: string[];
  technologies: string[];
  tech_verdict: string;
  findings: SalesIntelFinding[];
  // Lo que no se pudo averiguar.
  gaps: string[];
  // false = los buscadores no devolvieron nada; solo se leyó el sitio propio.
  web_evidence: boolean;
  buy_signals: SalesIntelSignal[];
  signals_summary: string;
  contacts: SalesIntelContact[];
  evidence: SalesIntelEvidence[];
  researched_at: string | null;
}

/** Una tarea planificada por el orquestador y ejecutada por un trabajador. */
/** Un paso que el backend reportó mientras atendía una petición larga. */
export interface ProgressStep {
  /** Agente que lo hizo (clave: planificador, catalogo, sri, investigacion…). */
  agent?: string;
  text: string;
  /** Lo que consultó para hacerlo: búsquedas, páginas, filtros. */
  detail?: string[];
  /** Es el resultado con el que el agente terminó. */
  done?: boolean;
  /** Segundos desde que empezó la petición. */
  at: number;
}

export interface EcChatTaskResult {
  label: string;
  lookup: boolean;
  error?: string | null;
  applied_filter: EcAppliedFilter;
  total: number;
  results: EcCompany[];
  // Solo en tareas de análisis (turnos de tipo "consultar").
  insight?: EcChatInsight | null;
  // Ausentes en respuestas antiguas: todo debe renderizar igual sin ellos.
  kind?: 'sector' | 'empresa' | 'analisis' | 'investigar';
  // Turnos "investigar": la ficha de venta (y puede no haber `results`).
  sales_intel?: SalesIntel | null;
  // Paginación (iteración 1).
  offset?: number;
  limit?: number;
  has_more?: boolean;
  // Respaldo fuera del registro (Apollo / web) cuando el catálogo no dio nada.
  external_results?: EcExternalCompany[];
  external_note?: string | null;
}

export interface EcExternalCompany {
  name: string;
  domain: string | null;
  location: string | null;
  contacts: number;
  titles: string[];
  providers: string[];
}

export interface EcChatResponse {
  answer: string;
  intent: string;
  // "buscar" (responde la tabla) | "consultar" (responde el texto).
  mode?: string;
  // Preguntas de seguimiento sugeridas para este turno (chips clicables).
  suggestions?: string[];
  // Tarea principal (la primera) — forma compatible con el chat clásico.
  applied_filter: EcAppliedFilter;
  results: EcCompany[];
  total: number;
  // --- hilo conversacional persistente ---
  conversation_id?: string | null;
  title?: string | null;
  // Número de secuencia del turno del asistente dentro del hilo.
  seq?: number | null;
  // Todas las tareas del turno (1..N, la principal primero).
  tasks?: EcChatTaskResult[];
  // Iteración 1: estado de la búsqueda (filtros editables, producto, selección).
  state?: EcChatState | null;
}

export interface EcChatConversationSummary {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface EcChatConversationsResult {
  items: EcChatConversationSummary[];
}

export interface EcChatMessage {
  seq: number;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
  // Turnos del asistente: traza estructurada para re-render idéntico al vivo.
  payload?: {
    intent?: string;
    mode?: string;
    suggestions?: string[];
    tasks?: EcChatTaskResult[];
    /** Paso a paso de los agentes, guardado con el turno. */
    trace?: ProgressStep[];
    state?: EcChatState | null;
  } | null;
}

export interface EcChatConversationDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  // En orden de secuencia (1, 2, 3…): el diálogo completo reproducible.
  messages: EcChatMessage[];
}

export interface EcCatalogStats {
  total: number;
  with_financials: number;
  latest_year: number | null;
}

export interface InterestFilter {
  name: string;
  titles: string[];
  seniorities: string[];
  industries: string[];
  org_locations: string[];
  employee_ranges: string[];
  keywords: string | null;
  enabled: boolean;
}

export interface CompanyRunStats {
  provider?: string;
  companies?: number;
  qualified?: number;
  researched?: number;
  contacts_saved?: number;
  error?: string | null;
  by_tech?: Record<string, number>;
}

export interface LeadImportResult {
  total: number;
  created: number;
  skipped: number;
}

export interface DashboardStats {
  total_leads: number;
  relevant_leads: number;
  avg_score: number;
  hot_leads: number;
  by_band: Record<string, number>;
  by_status: Record<string, number>;
  by_stage: Record<string, number>;
  monitored_profiles: number;
  active_profiles: number;
  total_runs: number;
  pending_drafts: number;
}

export interface WhatsAppStatus {
  enabled: boolean;
  connected: boolean;
  provider: string;
  detail: string;
  qr: string | null;
}

export interface LeadFilters {
  status?: string;
  stage?: string;
  relevant?: boolean;
  min_score?: number;
  search?: string;
}

export interface Health {
  status: string;
  app: string;
  environment: string;
  llm_provider: string;
  vector_store: string;
  crawler_provider: string;
}


// --- Proceso comercial, seguimiento y proyectos ---
export interface SalesActivity {
  id: string;
  company_id: string;
  company_name: string;
  project_id: string | null;
  type: string; // llamada | email | reunion | whatsapp | linkedin | nota | propuesta | cambio_etapa
  summary: string;
  outcome: string | null; // positivo | neutral | negativo | sin_respuesta
  contact_name: string | null;
  occurred_at: string;
  created_by: string;
  created_at: string;
}

export interface SalesTask {
  id: string;
  company_id: string;
  company_name: string;
  project_id: string | null;
  title: string;
  due_at: string | null;
  status: string; // pendiente | hecha
  overdue: boolean;
  done_at: string | null;
  assigned_to: string;
  created_by: string;
  created_at: string;
}

export interface SalesProject {
  id: string;
  company_id: string;
  company_name: string;
  name: string;
  description: string;
  status: string;
  amount: number | null;
  currency: string;
  expected_close_date: string | null; // YYYY-MM-DD
  start_date: string | null;
  end_date: string | null;
  owner: string;
  /** Probabilidad manual (0-100); null = la del estado. */
  probability: number | null;
  /** La que usa el forecast: manual, la del estado, 100 si ganado, 0 si perdido. */
  win_probability: number;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
}

export interface SalesNextTask {
  id: string;
  title: string;
  due_at: string | null;
  overdue: boolean;
}

export interface AccountCard {
  company_id: string;
  name: string;
  domain: string;
  industry: string | null;
  sales_stage: string;
  stage_changed_at: string | null;
  days_in_stage: number;
  lost_reason: string;
  fit_score: number | null;
  contacted_at: string | null;
  last_activity_at: string | null;
  last_activity_summary: string | null;
  next_task: SalesNextTask | null;
  pending_tasks: number;
  overdue_tasks: number;
  open_projects: number;
  pipeline_amount: number;
}

export interface SalesBoard {
  stages: { key: string; count: number; pipeline_amount: number }[];
  accounts: AccountCard[];
}

export interface SalesSummary {
  accounts_by_stage: Record<string, number>;
  open_accounts: number;
  won_accounts: number;
  lost_accounts: number;
  tasks_overdue: number;
  tasks_today: number;
  tasks_week: number;
  tasks_pending: number;
  activities_7d: number;
  pipeline_amount: number;
  won_amount: number;
  open_projects: number;
  active_projects: number;
}

export interface AccountSales {
  account: AccountCard;
  activities: SalesActivity[];
  tasks: SalesTask[];
  projects: SalesProject[];
}

export interface NextStepInput {
  title: string;
  due_at: string | null;
}

export interface ActivityInput {
  type: string;
  summary: string;
  outcome?: string | null;
  contact_name?: string | null;
  occurred_at?: string | null;
  project_id?: string | null;
  next_step?: NextStepInput | null;
}

export interface ActivityCreated {
  activity: SalesActivity;
  task: SalesTask | null;
}

export interface ActivityDraft {
  type: string;
  summary: string;
  outcome: string | null;
  contact_name: string | null;
  suggested_stage: string | null;
  next_step: NextStepInput | null;
  source: string; // llm | heuristic
}

export interface TaskInput {
  title: string;
  due_at?: string | null;
  project_id?: string | null;
  assigned_to?: string | null;
}

export interface ProjectInput {
  name: string;
  description?: string;
  status?: string;
  amount?: number | null;
  expected_close_date?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  owner?: string | null;
  probability?: number | null;
}

// --- forecast y metas ---
export interface ForecastLine {
  owner: string; // "" = sin responsable
  target: number;
  won: number;
  weighted: number;
  forecast: number;
  best_case: number;
  open_amount: number;
  gap: number;
  attainment: number | null; // 1 = 100 %
  forecast_attainment: number | null;
  won_count: number;
  lost_count: number;
  open_count: number;
  win_rate: number | null;
}

export interface Forecast {
  period: { key: string; kind: 'month' | 'quarter' | 'year'; start: string; end: string; previous: string; next: string };
  today: string;
  team: ForecastLine;
  owners: ForecastLine[];
  months: { year: number; month: number; target: number; won: number; weighted: number }[];
  deals: SalesProject[];
  slipped: SalesProject[];
  undated_count: number;
  undated_amount: number;
  avg_won_deal: number | null;
  avg_cycle_days: number | null;
  sellers: string[];
  default_probabilities: Record<string, number>;
}

export interface SalesTarget {
  owner: string;
  year: number;
  month: number;
  amount: number;
  currency: string;
  updated_by: string;
  updated_at: string;
}

// --- mapa de decisores (comité de compra + organigrama estimado) ---
export type CommitteeRole =
  | 'economic_buyer'
  | 'problem_owner'
  | 'technical_buyer'
  | 'influencer'
  | 'procurement'
  | 'other';

export interface CommitteeMember {
  person_id: string;
  name: string;
  title: string | null;
  role: CommitteeRole;
  role_label: string;
  reason: string;
  confidence: 'alta' | 'media' | 'baja';
  area: string;
  area_label: string;
  seniority_rank: number;
  seniority_label: string;
  source: string;
  has_email: boolean;
  has_phone: boolean;
  linkedin_url: string | null;
  angle: string;
  is_demo: boolean;
}

export interface CommitteeGap {
  role: CommitteeRole;
  role_label: string;
  search_titles: string[];
  message: string;
}

export interface OrgArea {
  key: string;
  label: string;
  member_ids: string[];
}

export interface BuyingCommittee {
  company_id: string;
  product_key: string;
  product_name: string;
  members: CommitteeMember[];
  gaps: CommitteeGap[];
  first_contact_id: string | null;
  first_contact_reason: string | null;
  org_top_ids: string[];
  org_areas: OrgArea[];
  estimated: boolean;
}

export interface FillGapsResult {
  committee: BuyingCommittee;
  searched_titles: string[];
  found: number;
  added: number;
  merged: number;
  message: string;
}

// --- primer contacto orquestado (redactor + validador) ---
export interface OutreachQualityIssue {
  severity: 'error' | 'warn';
  field: 'email' | 'linkedin' | 'call' | 'general';
  message: string;
  source: string;
}

export interface OutreachQuality {
  score: number;
  verdict: 'aprobado' | 'revisar' | 'rechazado';
  issues: OutreachQualityIssue[];
  reviewed_by: string[];
}

export interface OutreachTraceStep {
  agent: string;
  model: string;
  detail: string;
}

export interface AccountOutreachData {
  // Vacío ({}) hasta que se genera; los textos llegan juntos.
  email_subject: string;
  email_body: string;
  linkedin: string;
  call_script: string;
  recipient?: {
    person_id: string;
    name: string;
    title: string | null;
    role: CommitteeRole;
    role_label: string;
    angle: string;
    product_key?: string;
    product_name?: string;
  } | null;
  quality?: OutreachQuality | null;
  trace?: OutreachTraceStep[];
}

// --- integraciones configurables desde la vista (solo admin) ---
export interface IntegrationGroup {
  key: string;
  label: string;
  description: string;
  test: string | null;
}

export interface IntegrationField {
  key: string;
  label: string;
  group: string;
  kind: 'text' | 'secret' | 'url' | 'select' | 'bool' | 'routes' | 'int';
  options: string[];
  help: string;
  placeholder: string;
  source: 'vista' | 'env' | 'ninguno';
  value: string | null; // enmascarado si es secreto
  updated_at: string | null;
  updated_by: string | null;
}

export interface Integrations {
  groups: IntegrationGroup[];
  fields: IntegrationField[];
  llm: Record<string, unknown>;
}

export interface IntegrationTest {
  ok: boolean;
  message: string;
  status: number | null;
  checked_at: string;
}

// --- clientes actuales ---
/** Cuenta con la que ya trabajamos: queda fuera de toda búsqueda de prospectos. */
export interface Client {
  company_id: string;
  name: string;
  domain: string | null;
  ruc: string | null;
  industry: string | null;
  sales_stage: string;
  client_since: string | null;
  projects: number;
  won_projects: number;
  won_amount: number;
}
export interface ClientAddResult {
  client: Client;
  /** created = cuenta nueva · marked = cuenta existente marcada · already = ya era cliente */
  status: 'created' | 'marked' | 'already';
}
export interface ClientImportResult {
  received: number;
  marked: number;
  created: number;
  already: number;
  errors: string[];
  names: string[];
  message: string;
}
