package orderbook

import (
	"encoding/json"
	"sort"
	"sync"
	"time"

	"github.com/shopspring/decimal"
	"github.com/tent-of-trials/market/types"
)

// Order represents a single limit order.
type Order struct {
	ID        string          `json:"id"`
	Price     decimal.Decimal `json:"price"`
	Volume    decimal.Decimal `json:"volume"`
	Timestamp int64           `json:"timestamp"`
	Side      bool            `json:"side"` // true = buy/bid, false = sell/ask
}

// Config holds the configuration for an OrderBook.
type Config struct {
	MaxDepth       int
	PriceDecimals  int32
	VolumeDecimals int32
}

// snapshotEntry is the persistent representation of an order.
type snapshotEntry struct {
	ID        string `json:"id"`
	Price     string `json:"price"`
	Volume    string `json:"volume"`
	Timestamp int64  `json:"timestamp"`
}

// snapshotData is the full Snapshot format.
type snapshotData struct {
	Symbol string          `json:"symbol"`
	Bids   []snapshotEntry `json:"bids"`
	Asks   []snapshotEntry `json:"asks"`
}

// OrderBook maintains a sorted order book for a single symbol.
type OrderBook struct {
	symbol types.Symbol
	config Config

	mu     sync.RWMutex
	bids   []*Order // sorted descending by price
	asks   []*Order // sorted ascending by price
	orders map[string]*Order // order ID -> order
}

// NewOrderBook creates a new OrderBook for the given symbol.
func NewOrderBook(symbol types.Symbol, config Config) *OrderBook {
	return &OrderBook{
		symbol: symbol,
		config: config,
		bids:   make([]*Order, 0),
		asks:   make([]*Order, 0),
		orders: make(map[string]*Order),
	}
}

// Close performs any cleanup (currently a no-op, placeholder for future use).
func (ob *OrderBook) Close() {
	// No resources to release yet.
}

// AddOrder adds a new order to the book. Returns true if successful.
func (ob *OrderBook) AddOrder(order *Order) bool {
	ob.mu.Lock()
	defer ob.mu.Unlock()

	if _, exists := ob.orders[order.ID]; exists {
		return false // duplicate ID
	}

	if order.Side { // buy -> bids
		insertSortedDesc(&ob.bids, order)
	} else { // sell -> asks
		insertSortedAsc(&ob.asks, order)
	}
	ob.orders[order.ID] = order

	// Trim depths if needed
	if len(ob.bids) > ob.config.MaxDepth {
		removed := ob.bids[ob.config.MaxDepth:]
		ob.bids = ob.bids[:ob.config.MaxDepth]
		for _, o := range removed {
			delete(ob.orders, o.ID)
		}
	}
	if len(ob.asks) > ob.config.MaxDepth {
		removed := ob.asks[ob.config.MaxDepth:]
		ob.asks = ob.asks[:ob.config.MaxDepth]
		for _, o := range removed {
			delete(ob.orders, o.ID)
		}
	}

	return true
}

// CancelOrder removes an order by ID.
func (ob *OrderBook) CancelOrder(orderID string) bool {
	ob.mu.Lock()
	defer ob.mu.Unlock()

	o, ok := ob.orders[orderID]
	if !ok {
		return false
	}

	if o.Side {
		removeOrder(&ob.bids, orderID)
	} else {
		removeOrder(&ob.asks, orderID)
	}
	delete(ob.orders, orderID)
	return true
}

// GetBids returns a copy of the current bid orders.
func (ob *OrderBook) GetBids() []*Order {
	ob.mu.RLock()
	defer ob.mu.RUnlock()

	bids := make([]*Order, len(ob.bids))
	copy(bids, ob.bids)
	return bids
}

// GetAsks returns a copy of the current ask orders.
func (ob *OrderBook) GetAsks() []*Order {
	ob.mu.RLock()
	defer ob.mu.RUnlock()

	asks := make([]*Order, len(ob.asks))
	copy(asks, ob.asks)
	return tasks
}

// --------------------------
// Snapshot & Recovery (Issue #68)
// --------------------------

// Snapshot serializes the full order book state to a deterministic JSON byte slice.
// The output is deterministic because slices are sorted by price then timestamp,
// and the JSON field order is fixed by the struct definition.
func (ob *OrderBook) Snapshot() ([]byte, error) {
	ob.mu.RLock()
	defer ob.mu.RUnlock()

	// Convert internal orders to snapshot entries (sorted deterministically).
	// Bids are already sorted descending by price; we ensure stable order by time.
	// Asks are sorted ascending by price.
	bids := make([]snapshotEntry, 0, len(ob.bids))
	for _, o := range ob.bids {
		bids = append(bids, snapshotEntry{
			ID:        o.ID,
			Price:     o.Price.String(),
			Volume:    o.Volume.String(),
			Timestamp: o.Timestamp,
		})
	}

	asks := make([]snapshotEntry, 0, len(ob.asks))
	for _, o := range ob.asks {
		asks = append(asks, snapshotEntry{
			ID:        o.ID,
			Price:     o.Price.String(),
			Volume:    o.Volume.String(),
			Timestamp: o.Timestamp,
		})
	}

	data := snapshotData{
		Symbol: string(ob.symbol),
		Bids:   bids,
		Asks:   asks,
	}

	return json.Marshal(data)
}

// Recover restores the order book state from a snapshot JSON byte slice.
// The snapshot must have been produced by Snapshot and is expected to be valid.
// It clears the current order book and repopulates it.
func (ob *OrderBook) Recover(data []byte) error {
	ob.mu.Lock()
	defer ob.mu.Unlock()

	var snap snapshotData
	if err := json.Unmarshal(data, &snap); err != nil {
		return err
	}

	// Validate symbol matches
	if types.Symbol(snap.Symbol) != ob.symbol {
		return types.ErrSymbolMismatch // (we'll define this later or return a generic error)
	}

	// Clear current state
	ob.bids = make([]*Order, 0)
	ob.asks = make([]*Order, 0)
	ob.orders = make(map[string]*Order)

	// Rebuild bids
	for _, e := range snap.Bids {
		price, err := decimal.NewFromString(e.Price)
		if err != nil {
			return err
		}
		vol, err := decimal.NewFromString(e.Volume)
		if err != nil {
			return err
		}
		o := &Order{
			ID:        e.ID,
			Price:     price,
			Volume:    vol,
			Timestamp: e.Timestamp,
			Side:      true, // bid
		}
		insertSortedDesc(&ob.bids, o)
		ob.orders[o.ID] = o
	}

	// Rebuild asks
	for _, e := range snap.Asks {
		price, err := decimal.NewFromString(e.Price)
		if err != nil {
			return err
		}
		vol, err := decimal.NewFromString(e.Volume)
		if err != nil {
			return err
		}
		o := &Order{
			ID:        e.ID,
			Price:     price,
			Volume:    vol,
			Timestamp: e.Timestamp,
			Side:      false, // ask
		}
		insertSortedAsc(&ob.asks, o)
		ob.orders[o.ID] = o
	}

	return nil
}

// insertSortedDesc inserts order into slice sorted descending by price (then by time).
func insertSortedDesc(slice *[]*Order, order *Order) {
	i := sort.Search(len(*slice), func(i int) bool {
		if (*slice)[i].Price.Equal(order.Price) {
			return (*slice)[i].Timestamp >= order.Timestamp
		}
		return (*slice)[i].Price.LessThan(order.Price)
	})
	*slice = append((*slice)[:i], append([]*Order{order}, (*slice)[i:]...)...)
}

// insertSortedAsc inserts order into slice sorted ascending by price (then by time).
func insertSortedAsc(slice *[]*Order, order *Order) {
	i := sort.Search(len(*slice), func(i int) bool {
		if (*slice)[i].Price.Equal(order.Price) {
			return (*slice)[i].Timestamp > order.Timestamp
		}
		return (*slice)[i].Price.GreaterThan(order.Price)
	})
	*slice = append((*slice)[:i], append([]*Order{order}, (*slice)[i:]...)...)
}

// removeOrder removes an order by ID from a slice (assumes Mutex held).
func removeOrder(slice *[]*Order, id string) {
	for i, o := range *slice {
		if o.ID == id {
			*slice = append((*slice)[:i], (*slice)[i+1:]...)
			return
		}
	}
}
