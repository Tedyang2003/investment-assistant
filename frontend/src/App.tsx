import { BrowserRouter, Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { Board } from './pages/Board'
import { Discover } from './pages/Discover'
import { TickerDetail } from './pages/TickerDetail'

function navLinkClassName({ isActive }: { isActive: boolean }): string {
  return `chart-toolbar-btn${isActive ? ' active' : ''}`
}

function App() {
  return (
    <BrowserRouter>
      <h1 style={{ fontSize: '1.4rem' }}>Investment Assistant</h1>
      <nav className="chart-toolbar" style={{ marginBottom: 16 }}>
        <NavLink to="/board" className={navLinkClassName}>
          Board
        </NavLink>
        <NavLink to="/discover" className={navLinkClassName}>
          Discover
        </NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<Navigate to="/board" replace />} />
        <Route path="/board" element={<Board />} />
        <Route path="/discover" element={<Discover />} />
        <Route path="/tickers/:symbol" element={<TickerDetail />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App
