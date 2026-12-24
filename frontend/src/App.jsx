import Classroom from './pages/Classroom';
import { BrowserRouter, Routes, Route, Navigate, Outlet, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider, Loading, Empty } from './components/ui';
import AppLayout from './layouts/AppLayout';
import AuthPage from './pages/auth/AuthPages';
import Dashboard from './pages/Dashboard';
import Finance from './pages/Finance';
import Chat from './pages/Chat';
import CertificatesPage, { PublicCertificate } from './pages/Certificates';
import BranchesPage from './pages/admin/Branches';
import { MentorAssignments } from './pages/Mentors';
import { StudentsPage, CoursesPage } from './pages/admin/Management';
import { StaffPage, BatchesPage } from './pages/admin/TeamBatches';
import MaterialsPage from './pages/admin/Materials';
import { ReportsPage, ReportDetail, LearningPath } from './pages/reports/Reports';
import { PerformancePage, LeaderboardPage, NotificationsPage, SettingsPage, ProfilePage } from './pages/OtherPages';
import { APP_BASE_PATH } from './utils/paths';
import { AssignmentsPage, AssignmentDetail } from './pages/assignments/Assignments';
import AssignmentEditor from './pages/assignments/AssignmentEditor';
import GeneratorPage from './pages/admin/Generator';
import Workspace from './pages/coding/Workspace';
import { SubmissionsPage, SubmissionDetail } from './pages/submissions/Submissions';
function Protected({ role }) { const {user,loading}=useAuth();const {pathname}=useLocation();if(loading)return <div className="boot-loading"><Loading/></div>;if(!user)return <Navigate to={/^\/admin\/?$/i.test(pathname)?'/login?admin=1':'/login'} replace/>;if(role&&!(Array.isArray(role)?role:[role]).includes(user.role))return <Navigate to="/dashboard" replace/>;return <Outlet/>; }
export default function App(){return <BrowserRouter basename={APP_BASE_PATH}><AuthProvider><ToastProvider><Routes>
  <Route path="/login" element={<AuthPage/>}/><Route path="/certificates/:number" element={<PublicCertificate/>}/><Route path="/accept-invitation" element={<Navigate to="/login" replace/>}/><Route path="/reset-password" element={<Navigate to="/login" replace/>}/>
  <Route element={<Protected/>}><Route element={<AppLayout/>}>
    <Route element={<Protected role="admin"/>}><Route path="admin" element={<Navigate to="/dashboard" replace/>}/></Route>
    <Route index element={<Navigate to="/dashboard" replace/>}/><Route path="dashboard" element={<Dashboard/>}/><Route element={<Protected role={['admin','trainer','student']}/> }><Route path="classroom" element={<Classroom/>}/></Route><Route element={<Protected role={['admin','sales','trainer','student']}/> }><Route path="assignments" element={<AssignmentsPage/>}/><Route path="assignments/:id" element={<AssignmentDetail/>}/><Route path="submissions" element={<SubmissionsPage/>}/><Route path="submissions/:id" element={<SubmissionDetail/>}/></Route><Route element={<Protected role="student"/>}><Route path="workspace/:id" element={<Workspace/>}/></Route><Route element={<Protected role={['admin','sales','trainer']}/>}><Route path="assignments/new" element={<AssignmentEditor/>}/><Route path="assignments/:id/edit" element={<AssignmentEditor/>}/><Route path="generator" element={<GeneratorPage/>}/></Route><Route path="performance" element={<PerformancePage/>}/><Route path="reports" element={<ReportsPage/>}/><Route path="reports/:id" element={<ReportDetail/>}/><Route path="leaderboard" element={<LeaderboardPage/>}/><Route path="notifications" element={<NotificationsPage/>}/><Route path="profile" element={<ProfilePage/>}/>
    <Route element={<Protected role={['admin','sales','trainer']}/>}> <Route path="batches" element={<BatchesPage/>}/><Route path="students" element={<StudentsPage/>}/><Route path="students/:id" element={<PerformancePage/>}/><Route path="courses" element={<CoursesPage/>}/><Route path="topics" element={<CoursesPage topics/>}/></Route><Route element={<Protected role={['admin','sales']}/>}> <Route path="team" element={<StaffPage/>}/></Route><Route element={<Protected role={['admin','trainer']}/> }><Route path="materials" element={<MaterialsPage/>}/></Route><Route element={<Protected role="admin"/>}><Route path="settings" element={<SettingsPage/>}/></Route>
    <Route element={<Protected role={['admin','sales']}/> }><Route path="mentors" element={<MentorAssignments/>}/><Route path="branches" element={<BranchesPage/>}/></Route>
    <Route element={<Protected role="student"/>}><Route path="learning-path" element={<LearningPath/>}/></Route>
    <Route element={<Protected role={['admin','sales','student']}/> }><Route path="finance" element={<Finance/>}/></Route>
    <Route element={<Protected role={['admin','sales','student']}/> }><Route path="certificates" element={<CertificatesPage/>}/></Route>
    <Route element={<Protected role={['admin','trainer','student']}/> }><Route path="chat" element={<Chat/>}/></Route>
    <Route path="*" element={<Empty title="This page couldn’t be found" description="Choose a page from the navigation to continue."/>}/>
  </Route></Route></Routes></ToastProvider></AuthProvider></BrowserRouter>;}
