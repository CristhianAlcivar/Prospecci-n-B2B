import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { environment } from '../../environments/environment';
import {
  Integrations,
  IntegrationTest,
  BuyingCommittee,
  Client,
  ClientAddResult,
  ClientImportResult,
  FillGapsResult,
  AccountCard,
  AccountSales,
  ActivityCreated,
  ActivityDraft,
  ActivityInput,
  AgentRun,
  BringContactsResult,
  CompanyContact,
  CompanyDiscoverResult,
  CompanyEnrichResult,
  CompanyPeople,
  CompanyPerson,
  DashboardStats,
  DiscoverSummary,
  Draft,
  EcCatalogStats,
  EcChatContext,
  EcChatConversationDetail,
  EcChatInsight,
  EcChatConversationsResult,
  EcChatPatch,
  EcChatResponse,
  EcCompaniesResult,
  EcCompany,
  ProductCatalog,
  Health,
  InterestFilter,
  KnowledgeDoc,
  KnowledgeDocDetail,
  KnowledgeReindexResult,
  KnowledgeSearchResult,
  LeadDetail,
  LeadFilters,
  ProgressStep,
  LeadImportResult,
  LeadSummary,
  MarkContactedResult,
  PrepareSummary,
  ProspectFromRegistryResult,
  SalesActivity,
  SalesBoard,
  SalesIntel,
  SalesProject,
  SalesSummary,
  SalesTask,
  ProjectInput,
  Forecast,
  SalesTarget,
  TaskInput,
  ResearchDashboard,
  SalesProfile,
  TargetCompany,
  WeeklyDigest,
  WhatsAppStatus,
} from './models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);
  private base = environment.apiUrl;

  // --- meta ---
  health(): Observable<Health> {
    return this.http.get<Health>(`${this.base}/health`);
  }

  // --- dashboard ---
  dashboardStats(): Observable<DashboardStats> {
    return this.http.get<DashboardStats>(`${this.base}/dashboard/stats`);
  }

  // --- sales profiles ---
  listProfiles(): Observable<SalesProfile[]> {
    return this.http.get<SalesProfile[]>(`${this.base}/sales-profiles`);
  }
  createProfile(body: { profile_url: string; name: string; topic: string; notes?: string }) {
    return this.http.post<SalesProfile>(`${this.base}/sales-profiles`, body);
  }
  importProfiles(profiles: Array<{ profile_url: string; name?: string; topic?: string }>) {
    return this.http.post(`${this.base}/sales-profiles/import`, { profiles });
  }

  // --- workflows / runs ---
  runProspecting(body: { posts_per_profile?: number; engagers_per_post?: number }) {
    return this.http.post<AgentRun>(`${this.base}/workflows/prospecting/run`, body);
  }
  /** `limit` (opcional) acota a las N más recientes; sin él, el API devuelve 50. */
  listRuns(limit?: number): Observable<AgentRun[]> {
    const params = limit ? new HttpParams().set('limit', String(limit)) : undefined;
    return this.http.get<AgentRun[]>(`${this.base}/agent-runs`, { params });
  }

  // --- leads ---
  listLeads(filters: LeadFilters = {}): Observable<LeadSummary[]> {
    let params = new HttpParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        params = params.set(key, String(value));
      }
    });
    return this.http.get<LeadSummary[]>(`${this.base}/leads`, { params });
  }
  getLead(id: string): Observable<LeadDetail> {
    return this.http.get<LeadDetail>(`${this.base}/leads/${id}`);
  }
  updateLead(id: string, body: Partial<{ status: string; pipeline_stage: string; tags: string[]; relevant: boolean }>) {
    return this.http.patch<LeadDetail>(`${this.base}/leads/${id}`, body);
  }
  generateDraft(id: string, body: { channel?: string; instructions?: string }) {
    return this.http.post<Draft>(`${this.base}/leads/${id}/draft-message`, body);
  }
  enrichLead(id: string) {
    return this.http.post<LeadDetail>(`${this.base}/leads/${id}/enrich`, {});
  }

  // --- drafts ---
  listDrafts(status?: string): Observable<Draft[]> {
    let params = new HttpParams();
    if (status) params = params.set('status', status);
    return this.http.get<Draft[]>(`${this.base}/drafts`, { params });
  }
  approveDraft(id: string) {
    return this.http.post<Draft>(`${this.base}/drafts/${id}/approve`, {});
  }
  rejectDraft(id: string) {
    return this.http.post<Draft>(`${this.base}/drafts/${id}/reject`, {});
  }

  // --- knowledge (RAG) ---
  listKnowledge(): Observable<KnowledgeDoc[]> {
    return this.http.get<KnowledgeDoc[]>(`${this.base}/knowledge`);
  }
  getKnowledge(id: string): Observable<KnowledgeDocDetail> {
    return this.http.get<KnowledgeDocDetail>(`${this.base}/knowledge/${id}`);
  }
  uploadKnowledge(body: { title: string; content: string; doc_type: string; source?: string }) {
    return this.http.post<KnowledgeDoc>(`${this.base}/knowledge/upload`, body);
  }
  searchKnowledge(body: { query: string; top_k?: number }): Observable<KnowledgeSearchResult> {
    return this.http.post<KnowledgeSearchResult>(`${this.base}/knowledge/search`, body);
  }
  reindexKnowledge(): Observable<KnowledgeReindexResult> {
    return this.http.post<KnowledgeReindexResult>(`${this.base}/knowledge/reindex`, {});
  }

  // --- import leads ---
  importLeads(leads: unknown[]): Observable<LeadImportResult> {
    return this.http.post<LeadImportResult>(`${this.base}/leads/import`, { leads });
  }

  // --- qualified companies pipeline ---
  listCompanies(
    filters: {
      status?: string;
      tech_category?: string;
      min_score?: number;
      search?: string;
      /** true = solo ya contactadas; false = solo pendientes; omitir = todas. */
      contacted?: boolean;
      /** Por defecto el API devuelve 100 (máx. 500). */
      limit?: number;
    } = {},
  ): Observable<TargetCompany[]> {
    let params = new HttpParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        params = params.set(key, String(value));
      }
    });
    return this.http.get<TargetCompany[]>(`${this.base}/companies`, { params });
  }
  getCompany(id: string): Observable<TargetCompany> {
    return this.http.get<TargetCompany>(`${this.base}/companies/${id}`);
  }
  getCompanyPeople(id: string): Observable<CompanyPeople> {
    return this.http.get<CompanyPeople>(`${this.base}/companies/${id}/people`);
  }
  getCompanyContacts(id: string): Observable<CompanyContact[]> {
    return this.http.get<CompanyContact[]>(`${this.base}/companies/${id}/contacts`);
  }
  getBuyingCommittee(companyId: string, product?: string): Observable<BuyingCommittee> {
    let params = new HttpParams();
    if (product) params = params.set('product', product);
    return this.http.get<BuyingCommittee>(`${this.base}/companies/${companyId}/buying-committee`, { params });
  }
  fillCommitteeGaps(companyId: string, product?: string): Observable<FillGapsResult> {
    let params = new HttpParams();
    if (product) params = params.set('product', product);
    return this.http.post<FillGapsResult>(
      `${this.base}/companies/${companyId}/buying-committee/fill-gaps`,
      {},
      { params },
    );
  }
  enrichPerson(companyId: string, personId: string): Observable<CompanyPerson> {
    return this.http.post<CompanyPerson>(
      `${this.base}/companies/${companyId}/people/${personId}/enrich`,
      {},
    );
  }
  bringContacts(companyId: string): Observable<BringContactsResult> {
    return this.http.post<BringContactsResult>(
      `${this.base}/companies/${companyId}/contacts/bring`,
      {},
    );
  }
  enrichCompany(id: string): Observable<CompanyEnrichResult> {
    return this.http.post<CompanyEnrichResult>(`${this.base}/companies/${id}/enrich`, {});
  }
  generateBrief(id: string): Observable<TargetCompany> {
    return this.http.post<TargetCompany>(`${this.base}/companies/${id}/brief`, {});
  }
  generateOutreach(id: string, personId?: string, product?: string): Observable<TargetCompany> {
    let params = new HttpParams();
    if (personId) params = params.set('person_id', personId);
    if (product) params = params.set('product', product);
    return this.http.post<TargetCompany>(`${this.base}/companies/${id}/outreach`, {}, { params });
  }
  detectSignals(id: string): Observable<TargetCompany> {
    return this.http.post<TargetCompany>(`${this.base}/companies/${id}/signals`, {});
  }
  investigate(id: string): Observable<TargetCompany> {
    return this.http.post<TargetCompany>(`${this.base}/companies/${id}/investigate`, {});
  }
  /** One pass: deep investigation (first time / deep=true) + consultative brief. */
  consolidate(id: string, deep = false): Observable<TargetCompany> {
    return this.http.post<TargetCompany>(`${this.base}/companies/${id}/consolidate`, {}, {
      params: new HttpParams().set('deep', String(deep)),
    });
  }
  /** Panel de investigación: cobertura, páginas consultadas y últimas fichas. */
  researchDashboard(limit = 12): Observable<ResearchDashboard> {
    return this.http.get<ResearchDashboard>(`${this.base}/companies/research-dashboard`, {
      params: new HttpParams().set('limit', String(limit)),
    });
  }
  weeklyDigest(limit = 50, period = 'all', includeContacted = false): Observable<WeeklyDigest> {
    return this.http.get<WeeklyDigest>(`${this.base}/companies/digest`, {
      params: new HttpParams()
        .set('limit', String(limit))
        .set('period', period)
        .set('include_contacted', String(includeContacted)),
    });
  }
  /** "Ya la contacté": la empresa sale de prioridades, preparación y pipeline. */
  markContacted(
    id: string,
    body: { channel?: string; note?: string } = {},
  ): Observable<MarkContactedResult> {
    return this.http.post<MarkContactedResult>(`${this.base}/companies/${id}/contacted`, {
      channel: body.channel ?? null,
      note: body.note ?? '',
    });
  }
  /** Deshace la marca: la empresa vuelve a la rotación de prospección. */
  unmarkContacted(id: string): Observable<MarkContactedResult> {
    return this.http.delete<MarkContactedResult>(`${this.base}/companies/${id}/contacted`);
  }
  /** Marca varias de una vez (selección múltiple en la lista de empresas). */
  markManyContacted(
    ids: string[],
    body: { channel?: string; note?: string } = {},
  ): Observable<MarkContactedResult> {
    return this.http.post<MarkContactedResult>(`${this.base}/companies/contacted`, {
      company_ids: ids,
      channel: body.channel ?? null,
      note: body.note ?? '',
    });
  }
  /** Devuelve varias a la rotación (ids repetidos como query params). */
  unmarkManyContacted(ids: string[]): Observable<MarkContactedResult> {
    let params = new HttpParams();
    ids.forEach((id) => (params = params.append('company_ids', id)));
    return this.http.delete<MarkContactedResult>(`${this.base}/companies/contacted`, { params });
  }
  prepareAccounts(): Observable<PrepareSummary> {
    return this.http.post<PrepareSummary>(`${this.base}/companies/prepare`, {});
  }
  discoverRegistry(): Observable<DiscoverSummary> {
    return this.http.post<DiscoverSummary>(`${this.base}/companies/discover-registry`, {});
  }
  runCompanyPipeline(): Observable<AgentRun> {
    return this.http.post<AgentRun>(`${this.base}/companies/pipeline/run`, {});
  }
  getInterestFilter(): Observable<InterestFilter> {
    return this.http.get<InterestFilter>(`${this.base}/companies/interest-filter`);
  }
  saveInterestFilter(body: InterestFilter): Observable<InterestFilter> {
    return this.http.put<InterestFilter>(`${this.base}/companies/interest-filter`, body);
  }
  buildInterestFilterFromPrompt(prompt: string, save = false): Observable<InterestFilter> {
    return this.http.post<InterestFilter>(`${this.base}/companies/interest-filter/from-prompt`, {
      prompt,
      save,
    });
  }

  // --- company -> employees discovery (Apollo) ---
  discoverCompany(body: {
    domain: string;
    titles?: string[];
    seniorities?: string[];
    limit?: number;
  }): Observable<CompanyDiscoverResult> {
    return this.http.post<CompanyDiscoverResult>(`${this.base}/companies/discover`, body);
  }

  // --- Ecuador registry (SuperCías) + conversational search ---
  ecChat(
    message: string,
    conversationId?: string | null,
    progressId?: string,
    extra: { context?: EcChatContext; patch?: EcChatPatch } = {},
  ): Observable<EcChatResponse> {
    const body: Record<string, unknown> = { message, conversation_id: conversationId ?? null };
    if (extra.context) body['context'] = extra.context;
    if (extra.patch) body['patch'] = extra.patch;
    return this.http.post<EcChatResponse>(`${this.base}/ec-companies/chat`, body, this.tracked(progressId));
  }

  // Catálogo de soluciones SETEINFO (productos, casos de uso, cargos).
  // --- integraciones (claves y modelos) desde la vista: solo admin ---
  integrations(): Observable<Integrations> {
    return this.http.get<Integrations>(`${this.base}/settings/integrations`);
  }
  saveIntegrations(values: Record<string, string | boolean | null>): Observable<Integrations> {
    return this.http.put<Integrations>(`${this.base}/settings/integrations`, { values });
  }
  testIntegration(provider: string): Observable<IntegrationTest> {
    return this.http.post<IntegrationTest>(`${this.base}/settings/integrations/${provider}/test`, {});
  }
  products(): Observable<ProductCatalog> {
    return this.http.get<ProductCatalog>(`${this.base}/products`);
  }

  // Paso a paso de una petición larga: el cliente la nombra con
  // `X-Progress-Id` y consulta aquí lo que los agentes van reportando.
  progress(progressId: string): Observable<{ steps: ProgressStep[] }> {
    return this.http.get<{ steps: ProgressStep[] }>(`${this.base}/progress/${progressId}`);
  }
  private tracked(progressId?: string): { headers?: Record<string, string> } {
    return progressId ? { headers: { 'X-Progress-Id': progressId } } : {};
  }
  ecChatConversations(): Observable<EcChatConversationsResult> {
    return this.http.get<EcChatConversationsResult>(
      `${this.base}/ec-companies/chat/conversations`,
    );
  }
  ecChatConversation(id: string): Observable<EcChatConversationDetail> {
    return this.http.get<EcChatConversationDetail>(
      `${this.base}/ec-companies/chat/conversations/${id}`,
    );
  }
  listEcCompanies(
    filters: {
      q?: string;
      province?: string;
      activity?: string;
      min_revenue?: number;
      min_employees?: number;
      order_by?: string;
      limit?: number;
      offset?: number;
      country?: string;
      product?: string;
      min_tier?: string;
      has_phone?: boolean;
    } = {},
  ): Observable<EcCompaniesResult> {
    let params = new HttpParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        params = params.set(key, String(value));
      }
    });
    return this.http.get<EcCompaniesResult>(`${this.base}/ec-companies`, { params });
  }
  ecCompany(ruc: string, country?: string | null): Observable<EcCompany> {
    const params = country ? new HttpParams().set('country', country) : undefined;
    return this.http.get<EcCompany>(`${this.base}/ec-companies/${ruc}`, params ? { params } : {});
  }
  ecCatalogStats(): Observable<EcCatalogStats> {
    return this.http.get<EcCatalogStats>(`${this.base}/ec-companies/stats`);
  }
  // Promote a SuperCías company to a prospect + pull its employees (Apollo).
  prospectFromRegistry(ruc: string, domain?: string): Observable<ProspectFromRegistryResult> {
    return this.http.post<ProspectFromRegistryResult>(
      `${this.base}/companies/from-registry/${ruc}`,
      { domain: domain ?? null },
    );
  }

  // Ficha de venta de una empresa del registro: investiga la web y arma el
  // enfoque de llamada. Tarda decenas de segundos (≈1 min): la UI debe mostrar
  // un estado de carga que lo deje claro. Los campos ausentes no se envían
  // (el contrato los declara opcionales, no nulos).
  salesIntel(
    ruc: string,
    opts: { domain?: string; refresh?: boolean; progressId?: string } = {},
  ): Observable<SalesIntel> {
    const body: { domain?: string; refresh?: boolean } = {};
    if (opts.domain) body.domain = opts.domain;
    if (opts.refresh) body.refresh = true;
    return this.http.post<SalesIntel>(
      `${this.base}/ec-companies/${ruc}/sales-intel`,
      body,
      this.tracked(opts.progressId),
    );
  }

  // --- proceso comercial / seguimiento / proyectos ---
  private query(filters: Record<string, string | number | undefined | null>): HttpParams {
    let params = new HttpParams();
    Object.entries(filters).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') params = params.set(k, String(v));
    });
    return params;
  }
  salesBoard(search = ''): Observable<SalesBoard> {
    return this.http.get<SalesBoard>(`${this.base}/sales/board`, { params: this.query({ search }) });
  }
  salesSummary(): Observable<SalesSummary> {
    return this.http.get<SalesSummary>(`${this.base}/sales/summary`);
  }
  companySales(id: string): Observable<AccountSales> {
    return this.http.get<AccountSales>(`${this.base}/companies/${id}/sales`);
  }
  setCompanyStage(
    id: string,
    body: { stage: string; note?: string; lost_reason?: string },
  ): Observable<AccountCard> {
    return this.http.put<AccountCard>(`${this.base}/companies/${id}/stage`, body);
  }
  createActivity(id: string, body: ActivityInput): Observable<ActivityCreated> {
    return this.http.post<ActivityCreated>(`${this.base}/companies/${id}/activities`, body);
  }
  deleteActivity(activityId: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/sales/activities/${activityId}`);
  }
  listActivities(limit = 50): Observable<SalesActivity[]> {
    return this.http.get<SalesActivity[]>(`${this.base}/sales/activities`, {
      params: this.query({ limit }),
    });
  }
  interpretActivity(id: string, text: string): Observable<ActivityDraft> {
    return this.http.post<ActivityDraft>(`${this.base}/companies/${id}/sales/interpret`, { text });
  }
  createTask(id: string, body: TaskInput): Observable<SalesTask> {
    return this.http.post<SalesTask>(`${this.base}/companies/${id}/tasks`, body);
  }
  /** Parcial: `due_at: null` explícito borra la fecha; omitirlo la deja igual. */
  updateTask(
    taskId: string,
    body: { title?: string; due_at?: string | null; status?: string; assigned_to?: string },
  ): Observable<SalesTask> {
    return this.http.patch<SalesTask>(`${this.base}/sales/tasks/${taskId}`, body);
  }
  deleteTask(taskId: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/sales/tasks/${taskId}`);
  }
  listTasks(
    filters: { status?: string; scope?: string; company_id?: string } = {},
  ): Observable<SalesTask[]> {
    return this.http.get<SalesTask[]>(`${this.base}/sales/tasks`, { params: this.query(filters) });
  }
  listProjects(
    filters: { status?: string; company_id?: string; search?: string } = {},
  ): Observable<SalesProject[]> {
    return this.http.get<SalesProject[]>(`${this.base}/sales/projects`, {
      params: this.query(filters),
    });
  }
  createProject(id: string, body: ProjectInput): Observable<SalesProject> {
    return this.http.post<SalesProject>(`${this.base}/companies/${id}/projects`, body);
  }
  updateProject(projectId: string, body: Partial<ProjectInput>): Observable<SalesProject> {
    return this.http.patch<SalesProject>(`${this.base}/sales/projects/${projectId}`, body);
  }
  deleteProject(projectId: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/sales/projects/${projectId}`);
  }
  salesForecast(period?: string): Observable<Forecast> {
    return this.http.get<Forecast>(`${this.base}/sales/forecast`, { params: this.query({ period }) });
  }
  /** `amount` null o 0 elimina la meta (responde null). */
  setSalesTarget(body: { owner: string; year: number; month: number; amount: number | null }): Observable<SalesTarget | null> {
    return this.http.put<SalesTarget | null>(`${this.base}/sales/targets`, body);
  }

  // --- clientes actuales ---
  listClients(search?: string): Observable<Client[]> {
    return this.http.get<Client[]>(`${this.base}/clients`, { params: this.query({ search }) });
  }
  addClient(body: { name?: string; ruc?: string | null; domain?: string | null }): Observable<ClientAddResult> {
    return this.http.post<ClientAddResult>(`${this.base}/clients`, body);
  }
  importClientsFile(file: File): Observable<ClientImportResult> {
    const form = new FormData();
    form.append('file', file, file.name);
    return this.http.post<ClientImportResult>(`${this.base}/clients/import`, form);
  }
  importClientsText(text: string): Observable<ClientImportResult> {
    return this.http.post<ClientImportResult>(`${this.base}/clients/import-text`, { text });
  }
  markClient(companyId: string): Observable<Client> {
    return this.http.put<Client>(`${this.base}/companies/${companyId}/client`, {});
  }
  unmarkClient(companyId: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/companies/${companyId}/client`);
  }

  // --- whatsapp (experimental) ---
  whatsappStatus(): Observable<WhatsAppStatus> {
    return this.http.get<WhatsAppStatus>(`${this.base}/whatsapp/status`);
  }
  whatsappPair(): Observable<WhatsAppStatus> {
    return this.http.post<WhatsAppStatus>(`${this.base}/whatsapp/pair`, {});
  }
}
