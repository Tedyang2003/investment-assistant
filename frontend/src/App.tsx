import { useState } from 'react'
import { Board } from './pages/Board'
import { TickerDetail } from './pages/TickerDetail'

function App() {
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null)

  return (
    <>
      <h1 style={{ fontSize: '1.4rem' }}>Investment Assistant</h1>
      {selectedSymbol ? (
        <TickerDetail symbol={selectedSymbol} onBack={() => setSelectedSymbol(null)} />
      ) : (
        <Board onSelectTicker={setSelectedSymbol} />
      )}
    </>
  )
}

export default App
