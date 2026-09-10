import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { environment } from '../../environments/environment';
import {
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
  EcChatConversationDetail,
  EcChatConversationsResult,
  EcChatResponse,
  EcCompaniesResult,
  EcCompany,
  Health,
  InterestFilter,
  KnowledgeDoc,
  KnowledgeDocDetail,
  KnowledgeReindexResult,
  KnowledgeSearchResult,
  LeadDetail,
  LeadFilters,
  LeadImportResult,
  LeadSummary,
  MarkContactedResult,
  PrepareSummary,
  ProspectFromRegistryResult,
  ResearchDashboard,
  SalesProfile,
  TargetCompany,
  TechDetection,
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
  listRuns(): Observable<AgentRun[]> {
    return this.http.get<AgentRun[]>(`${this.base}/agent-runs`);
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

  // --- tech detection (technographics) ---
  analyzeCompanies(domains: string[]): Observable<TechDetection[]> {
    return this.http.post<TechDetection[]>(`${this.base}/tech/analyze`, { domains });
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
  generateOutreach(id: string): Observable<TargetCompany> {
    return this.http.post<TargetCompany>(`${this.base}/companies/${id}/outreach`, {});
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
  ecChat(message: string, conversationId?: string | null): Observable<EcChatResponse> {
    return this.http.post<EcChatResponse>(`${this.base}/ec-companies/chat`, {
      message,
      conversation_id: conversationId ?? null,
    });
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
  ecCompany(ruc: string): Observable<EcCompany> {
    return this.http.get<EcCompany>(`${this.base}/ec-companies/${ruc}`);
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

  // --- whatsapp (experimental) ---
  whatsappStatus(): Observable<WhatsAppStatus> {
    return this.http.get<WhatsAppStatus>(`${this.base}/whatsapp/status`);
  }
  whatsappPair(): Observable<WhatsAppStatus> {
    return this.http.post<WhatsAppStatus>(`${this.base}/whatsapp/pair`, {});
  }
}
