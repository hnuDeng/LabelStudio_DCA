import { Suspense, lazy, useState } from 'react';
import { BrowserRouter, Routes, Route, NavLink, useLocation } from 'react-router-dom';
import { LayoutDashboard, Brain, Activity, ShieldCheck } from 'lucide-react';
import { ProjectContext } from './pages/workbenchState';
import './workbench.css';

const Dashboard = lazy(() => import('./pages/Dashboard'));
const ActiveLearning = lazy(() => import('./pages/ActiveLearning'));
const DataQuality = lazy(() => import('./pages/DataQuality'));
const DriftDetection = lazy(() => import('./pages/DriftDetection'));

const links = [
  { path: '/', title: 'Dashboard', Icon: LayoutDashboard },
  { path: '/active-learning', title: 'Active Learning', Icon: Brain },
  { path: '/data-quality', title: 'Data Quality', Icon: ShieldCheck },
  { path: '/drift-detection', title: 'Drift Detection', Icon: Activity },
];

function Sidebar() {
  return <aside className="sidebar">
    <div className="sidebar-brand"><Brain size={28} /> DCA Studio</div>
    <nav className="nav-menu" aria-label="Workbench">
      {links.map(({ path, title, Icon }) => <NavLink key={path} to={path} end
        className={({ isActive }) => isActive ? 'nav-link active' : 'nav-link'}>
        <Icon size={20} /> <span>{title}</span>
      </NavLink>)}
    </nav>
  </aside>;
}

function Topbar({ projectId, setProjectId, token, setToken }: {
  projectId: number; setProjectId: (value: number) => void; token: string; setToken: (value: string) => void;
}) {
  const location = useLocation();
  const [input, setInput] = useState(String(projectId));
  const title = links.find((link) => link.path === location.pathname)?.title ?? 'Dashboard';
  return <header className="workbench-topbar">
    <div><h1 className="page-title">{title}</h1><small>Project {projectId}</small></div>
    <form className="workbench-controls" onSubmit={(event) => {
      event.preventDefault();
      const id = Number(input);
      if (Number.isSafeInteger(id) && id > 0) setProjectId(id);
    }}>
      <label className="workbench-field">Project ID
        <input type="number" min="1" required value={input} onChange={(event) => setInput(event.target.value)} />
      </label>
      <button className="btn btn-outline" type="submit">Switch project</button>
      <label className="workbench-field">Operator token
        <input type="password" autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} />
      </label>
    </form>
  </header>;
}

export default function App() {
  const [projectId, setProjectId] = useState(1);
  const [token, setToken] = useState('');
  return <BrowserRouter>
    <ProjectContext.Provider value={{ projectId, token }}>
      <div className="app-container">
        <Sidebar />
        <main className="main-content">
          <Topbar projectId={projectId} setProjectId={setProjectId} token={token} setToken={setToken} />
          <Suspense key={projectId} fallback={<p role="status">Loading view…</p>}>
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/active-learning" element={<ActiveLearning />} />
              <Route path="/data-quality" element={<DataQuality />} />
              <Route path="/drift-detection" element={<DriftDetection />} />
            </Routes>
          </Suspense>
        </main>
      </div>
    </ProjectContext.Provider>
  </BrowserRouter>;
}
