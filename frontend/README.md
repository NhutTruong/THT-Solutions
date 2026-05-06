# Reputa Demo Frontend

Modern React + Vite frontend for Reputa Demo.

## 🚀 Quick Start

### Prerequisites

- Node.js 18+ installed
- Backend running at http://127.0.0.1:8000

### Installation

```bash
# Install dependencies
npm install
```

### Development

```bash
# Start development server
npm run dev
```

Frontend will run at: **http://localhost:3000**

### Build

```bash
# Build for production
npm run build
```

## 📁 Project Structure

```
src/
├── pages/
│   ├── Home.jsx          # Sentiment analysis page
│   └── Dashboard.jsx     # Statistics dashboard
├── components/
│   ├── Layout.jsx        # Main layout with navigation
│   └── SentimentResult.jsx  # Sentiment analysis result display
├── services/
│   └── api.js           # API client (Axios)
├── App.jsx              # Main app component
├── main.jsx             # Entry point
└── index.css            # Tailwind CSS styles
```

## 🎨 Features

### Home Page
- Textarea for inputting news/article content
- "Analyze Sentiment" button
- Real-time sentiment analysis
- Visual result display with:
  - Sentiment label (Positive/Neutral/Negative)
  - Confidence score with progress bar

### Dashboard Page
- Statistics cards (Total, Positive, Neutral, Negative)
- Interactive charts (Pie & Bar charts)
- Time period selector (7/30/90 days)
- Top topics list

## 🔧 Tech Stack

- **React 18** - UI library
- **Vite** - Build tool
- **Tailwind CSS** - Styling
- **Axios** - HTTP client
- **Chart.js** - Data visualization
- **React Router** - Navigation

## 📡 API Endpoints

The frontend calls these backend endpoints:

- `POST /api/v1/analyze` - Analyze sentiment (no auth)
- `GET /api/v1/statistics/dashboard/public` - Get dashboard stats (no auth)

## 🎯 Usage

1. **Analyze Sentiment:**
   - Go to Home page
   - Enter text in textarea
   - Click "Phân tích Sắc thái"
   - View results

2. **View Dashboard:**
   - Go to Dashboard page
   - Select time period (7/30/90 days)
   - View statistics and charts

## 🐛 Troubleshooting

### CORS Error
Make sure backend CORS is configured to allow `http://localhost:3000`

### API Connection Error
- Check backend is running at http://127.0.0.1:8000
- Check backend logs for errors
- Verify API endpoints in Swagger: http://127.0.0.1:8000/docs

### Build Errors
```bash
# Clear cache and reinstall
rm -rf node_modules package-lock.json
npm install
```

---

**Happy coding!** 🎉
