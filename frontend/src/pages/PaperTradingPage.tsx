import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/authContext'
import PaperOrders from '../components/PaperOrders'
import UserCash from '../components/UserCash'
import '../styles/DashboardPage.css'
import '../styles/WatchlistPage.css'

export default function PaperTradingPage() {
  const auth = useAuth()
  const enabled = import.meta.env.VITE_PAPER_TRADING_ENABLED === 'true'
  useEffect(() => { document.title = 'Paper trading | MarketSim' }, [])
  if (auth.status !== 'signed_in') return null
  return <div className="dashboard-page"><main className="dashboard-main">
    <div className="dashboard-intro"><h1>Paper trading</h1>
      <p>All funds are virtual. {enabled ? 'Orders use recorded end-of-day prices.' : 'Trading is unavailable.'} Cash excludes the value of holdings.</p></div>
    <nav className="watchlist-navigation"><Link to="/account">Account</Link><Link to="/dashboard">Demo dashboard</Link>
      {enabled && import.meta.env.VITE_STOCK_SEARCH_ENABLED === 'true' && <Link to="/stocks/search">Discover stocks to trade</Link>}
    </nav>
    {enabled ? <PaperOrders accountPage /> : <UserCash key={auth.user.id} owner={auth.user.id} />}
  </main></div>
}
