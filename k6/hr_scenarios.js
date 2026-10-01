import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

// Custom metrics
const vacancyCreated = new Counter('vacancy_created');
const applicationSubmitted = new Counter('application_submitted');
const applicationProcessed = new Counter('application_processed');
const diiaVerified = new Counter('diia_verified');
const onboarded = new Counter('onboarded');
const contractGenerated = new Counter('contract_generated');
const screeningTriggered = new Counter('screening_triggered');

const vacancyCreateFailRate = new Rate('vacancy_create_fail_rate');
const applicationSubmitFailRate = new Rate('application_submit_fail_rate');
const processFailRate = new Rate('process_fail_rate');
const diiaFailRate = new Rate('diia_fail_rate');
const onboardFailRate = new Rate('onboard_fail_rate');
const contractFailRate = new Rate('contract_fail_rate');
const screeningFailRate = new Rate('screening_fail_rate');

const vacancyCreateDuration = new Trend('vacancy_create_duration');
const applicationSubmitDuration = new Trend('application_submit_duration');
const processDuration = new Trend('process_duration');
const diiaDuration = new Trend('diia_duration');
const onboardDuration = new Trend('onboard_duration');
const contractDuration = new Trend('contract_duration');
const screeningDuration = new Trend('screening_duration');

// Test configuration via environment variables
export const options = {
  scenarios: {
    // Ramp-up scenario for stress testing
    stress_test: {
      executor: 'ramping-vus',
      startVUs: 1,
      stages: [
        { duration: '30s', target: Number(__ENV.VUS || 10) },  // Ramp up
        { duration: '1m', target: Number(__ENV.VUS || 10) },   // Stay at target
        { duration: '30s', target: 0 },                         // Ramp down
      ],
      gracefulRampDown: '10s',
    },
    // Constant load scenario for baseline
    constant_load: {
      executor: 'constant-vus',
      vus: Number(__ENV.VUS_CONSTANT || 5),
      duration: __ENV.DURATION || '1m',
      startTime: '10s',  // Start after stress test begins
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<2000'],      // 95% of requests under 2s
    http_req_failed: ['rate<0.05'],          // Error rate under 5%
    vacancy_create_fail_rate: ['rate<0.1'],  // Vacancy create fail rate under 10%
    application_submit_fail_rate: ['rate<0.1'],
    process_fail_rate: ['rate<0.1'],
    diia_fail_rate: ['rate<0.1'],
    onboard_fail_rate: ['rate<0.1'],
    contract_fail_rate: ['rate<0.1'],
    screening_fail_rate: ['rate<0.1'],
  },
};

const baseUrl = __ENV.BASE_URL || 'http://localhost:8080';

// Shared state for test data
let sharedVacancyId = 0;
let sharedCandidateEmail = `candidate-${Date.now()}@k6-test.com`;
let sharedApplicationId = 0;
let sharedResumeId = 0;
let sharedCandidateId = 0;

// Recruiter and HR Manager IDs (from seed data)
const RECRUITER_ID = 1;  // Олена Петренко
const HR_MANAGER_ID = 2;  // Андрій Коваленко

// Helper: headers for authenticated requests
function recruiterHeaders() {
  return {
    'Content-Type': 'application/json',
    'X-Employee-ID': String(RECRUITER_ID),
  };
}

function hrManagerHeaders() {
  return {
    'Content-Type': 'application/json',
    'X-Employee-ID': String(HR_MANAGER_ID),
  };
}

function publicHeaders() {
  return {
    'Content-Type': 'application/json',
  };
}

// Helper: check response and record metrics
function checkResponse(response, checks, failRateMetric, durationMetric) {
  const success = check(response, checks);
  failRateMetric.add(!success);
  durationMetric.add(response.timings.duration);
  return success;
}

export function setup() {
  // Verify health endpoint before starting
  const health = http.get(`${baseUrl}/health`);
  if (health.status !== 200) {
    throw new Error(`Health check failed: ${health.status} - ${health.body}`);
  }
  console.log('Health check passed, starting load test...');
  return { baseUrl };
}

export default function (data) {
  const vuId = __VU;
  const iterId = __ITER;

  // === Phase 1: Health Check (every iteration) ===
  const health = http.get(`${baseUrl}/health`);
  check(health, { 'health is 200': (r) => r.status === 200 });

  // === Phase 2: Recruiter creates vacancy ===
  const vacancyPayload = JSON.stringify({
    title: `Load Test Vacancy ${vuId}-${iterId}`,
    description: 'Automated load test vacancy',
    requirements: 'Python, FastAPI, PostgreSQL, Docker, Kubernetes, REST APIs, 3+ years experience',
    budget: 50000 + (vuId * 1000),
    currency: 'UAH',
    department_id: 2,
  });

  const createStart = new Date();
  const createVacancy = http.post(
    `${baseUrl}/api/v1/vacancies`,
    vacancyPayload,
    { headers: recruiterHeaders() }
  );
  vacancyCreateDuration.add(new Date() - createStart);

  const vacancySuccess = checkResponse(createVacancy, {
    'vacancy created 201': (r) => r.status === 201,
    'has vacancy id': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.id && body.id > 0;
      } catch {
        return false;
      }
    },
  }, vacancyCreateFailRate, vacancyCreateDuration);

  let vacancyId = 0;
  if (vacancySuccess) {
    try {
      const body = JSON.parse(createVacancy.body);
      vacancyId = body.id;
      sharedVacancyId = vacancyId;  // Share for other VUs
      vacancyCreated.add(1);
    } catch (e) {
      console.log(`Failed to parse vacancy response: ${e}`);
    }
  }

  if (!vacancyId) {
    // Can't continue without vacancy
    sleep(1);
    return;
  }

  // === Phase 3: Recruiter publishes vacancy ===
  const publish = http.put(
    `${baseUrl}/api/v1/vacancies/${vacancyId}/publish`,
    null,
    { headers: recruiterHeaders() }
  );
  check(publish, { 'vacancy published 200': (r) => r.status === 200 });

  // Small delay to simulate real workflow
  sleep(Math.random() * 0.5 + 0.1);

  // === Phase 4: Candidate applies (triggers AI screening) ===
  const candidateEmail = `candidate-${vuId}-${iterId}-${Date.now()}@k6-test.com`;
  const applyPayload = JSON.stringify({
    vacancy_id: vacancyId,
    full_name: `Candidate ${vuId}-${iterId}`,
    email: candidateEmail,
    phone: `+38050${String(vuId).padStart(2, '0')}${String(iterId).padStart(6, '0')}`,
    skills_text: 'Python, FastAPI, PostgreSQL, Docker, Kubernetes, REST APIs, Git, CI/CD, 4 years experience',
    identity_number: `12345${String(vuId).padStart(2, '0')}${String(iterId).padStart(3, '0')}`,
  });

  const applyStart = new Date();
  const apply = http.post(
    `${baseUrl}/api/v1/applications`,
    applyPayload,
    { headers: publicHeaders() }
  );
  applicationSubmitDuration.add(new Date() - applyStart);

  const applySuccess = checkResponse(apply, {
    'application created 201': (r) => r.status === 201,
    'has application id': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.id && body.id > 0;
      } catch {
        return false;
      }
    },
  }, applicationSubmitFailRate, applicationSubmitDuration);

  let applicationId = 0;
  let resumeId = 0;
  let candidateId = 0;
  if (applySuccess) {
    try {
      const body = JSON.parse(apply.body);
      applicationId = body.id;
      resumeId = body.resume_id;
      candidateId = body.candidate_id;
      sharedApplicationId = applicationId;
      sharedResumeId = resumeId;
      sharedCandidateId = candidateId;
      applicationSubmitted.add(1);
    } catch (e) {
      console.log(`Failed to parse application response: ${e}`);
    }
  }

  if (!applicationId) {
    sleep(1);
    return;
  }

  // === Phase 5: Candidate checks application status ===
  const statusCheck = http.get(
    `${baseUrl}/api/v1/applications/${applicationId}`,
    { headers: publicHeaders() }
  );
  check(statusCheck, { 'application status 200': (r) => r.status === 200 });

  sleep(Math.random() * 0.5 + 0.1);

  // === Phase 6: Recruiter processes application ===
  const processPayload = JSON.stringify({
    status: 'under_review',
    recruiter_notes: 'Load test - good match',
  });

  const processStart = new Date();
  const process = http.put(
    `${baseUrl}/api/v1/applications/${applicationId}/process`,
    processPayload,
    { headers: recruiterHeaders() }
  );
  processDuration.add(new Date() - processStart);

  const processSuccess = checkResponse(process, {
    'application processed 200': (r) => r.status === 200,
    'status updated': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.status === 'under_review';
      } catch {
        return false;
      }
    },
  }, processFailRate, processDuration);

  if (processSuccess) {
    applicationProcessed.add(1);
  }

  sleep(Math.random() * 0.5 + 0.1);

  // === Phase 7: HR Manager verifies via Diia ===
  const diiaPayload = JSON.stringify({
    identity_number: `12345${String(vuId).padStart(2, '0')}${String(iterId).padStart(3, '0')}`,
    candidate_id: candidateId,
  });

  const diiaStart = new Date();
  const diia = http.post(
    `${baseUrl}/api/v1/diia/verify`,
    diiaPayload,
    { headers: hrManagerHeaders() }
  );
  diiaDuration.add(new Date() - diiaStart);

  const diiaSuccess = checkResponse(diia, {
    'diia verify 200': (r) => r.status === 200,
    'verified true': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.verified === true && body.data && body.data.identity_number;
      } catch {
        return false;
      }
    },
  }, diiaFailRate, diiaDuration);

  if (diiaSuccess) {
    diiaVerified.add(1);
  }

  sleep(Math.random() * 0.5 + 0.1);

  // === Phase 8: HR Manager onboards candidate ===
  const onboardPayload = JSON.stringify({
    candidate_id: candidateId,
    identity_number: `12345${String(vuId).padStart(2, '0')}${String(iterId).padStart(3, '0')}`,
    position: 'Python Developer',
    department_id: 2,
  });

  const onboardStart = new Date();
  const onboard = http.post(
    `${baseUrl}/api/v1/employees/${HR_MANAGER_ID}/onboard`,
    onboardPayload,
    { headers: hrManagerHeaders() }
  );
  onboardDuration.add(new Date() - onboardStart);

  const onboardSuccess = checkResponse(onboard, {
    'onboard 201': (r) => r.status === 201,
    'has employee_id': (r) => {
      try {
        const body = JSON.parse(r.body);
        return body.employee_id && body.employee_id > 0;
      } catch {
        return false;
      }
    },
  }, onboardFailRate, onboardDuration);

  let employeeId = 0;
  if (onboardSuccess) {
    try {
      const body = JSON.parse(onboard.body);
      employeeId = body.employee_id;
      onboarded.add(1);
    } catch (e) {
      console.log(`Failed to parse onboard response: ${e}`);
    }
  }

  sleep(Math.random() * 0.5 + 0.1);

  // === Phase 9: HR Manager generates contract ===
  if (employeeId) {
    const contractPayload = JSON.stringify({
      employee_id: employeeId,
    });

    const contractStart = new Date();
    const contract = http.post(
      `${baseUrl}/api/v1/employees/${HR_MANAGER_ID}/contract`,
      contractPayload,
      { headers: hrManagerHeaders() }
    );
    contractDuration.add(new Date() - contractStart);

    const contractSuccess = checkResponse(contract, {
      'contract 200': (r) => r.status === 200,
      'has contract text': (r) => {
        try {
          const body = JSON.parse(r.body);
          return body.contract && body.contract.length > 0;
        } catch {
          return false;
        }
      },
    }, contractFailRate, contractDuration);

    if (contractSuccess) {
      contractGenerated.add(1);
    }
  }

  sleep(Math.random() * 0.5 + 0.1);

  // === Phase 10: Standalone AI screening ===
  if (resumeId) {
    const screeningPayload = JSON.stringify({
      resume_id: resumeId,
      vacancy_id: vacancyId,
    });

    const screeningStart = new Date();
    const screening = http.post(
      `${baseUrl}/api/v1/screening`,
      screeningPayload,
      { headers: recruiterHeaders() }
    );
    screeningDuration.add(new Date() - screeningStart);

    const screeningSuccess = checkResponse(screening, {
      'screening 200': (r) => r.status === 200,
      'has match_score': (r) => {
        try {
          const body = JSON.parse(r.body);
          return typeof body.match_score === 'number' && body.match_score >= 0 && body.match_score <= 1;
        } catch {
          return false;
        }
      },
    }, screeningFailRate, screeningDuration);

    if (screeningSuccess) {
      screeningTriggered.add(1);
    }
  }

  // Small delay between iterations
  sleep(Math.random() * 0.3 + 0.1);
}

export function teardown(data) {
  console.log('Load test completed');
  console.log(`Base URL: ${baseUrl}`);
}