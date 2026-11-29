(() => {
  'use strict';
  const root = document.getElementById('adminDashboard');
  if (!root) return;

  let trend = [];
  let status = {};
  try {
    trend = JSON.parse(root.dataset.trend || '[]');
    status = JSON.parse(root.dataset.status || '{}');
  } catch (error) {
    console.error('AttendAI dashboard chart data could not be parsed.');
    return;
  }

  const renderCharts = () => {
    if (typeof window.Chart === 'undefined') return;
    const trendCanvas = document.getElementById('attendanceTrendChart');
    if (trendCanvas) {
      new window.Chart(trendCanvas, {
        type: 'line',
        data: {
          labels: trend.map(item => item.label),
          datasets: [
            { label: 'Total records', data: trend.map(item => item.total), borderColor: '#32c5df', backgroundColor: 'rgba(50,197,223,.12)', fill: true, tension: .38, borderWidth: 2.5, pointRadius: 3, pointHoverRadius: 5 },
            { label: 'Present / late', data: trend.map(item => item.present), borderColor: '#35d39a', backgroundColor: 'rgba(53,211,154,.08)', fill: false, tension: .38, borderWidth: 2.5, pointRadius: 3, pointHoverRadius: 5 }
          ]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          interaction: { mode: 'index', intersect: false },
          plugins: { legend: { display: false }, tooltip: { backgroundColor: '#101f31', padding: 12, titleColor: '#fff', bodyColor: '#d6e2ee' } },
          scales: {
            x: { grid: { display: false }, ticks: { color: '#8293a8' } },
            y: { beginAtZero: true, grid: { color: 'rgba(130,147,168,.14)' }, ticks: { precision: 0, color: '#8293a8' } }
          }
        }
      });
    }
    const statusCanvas = document.getElementById('attendanceStatusChart');
    if (statusCanvas) {
      new window.Chart(statusCanvas, {
        type: 'doughnut',
        data: {
          labels: ['Present', 'Late', 'Absent', 'Rejected'],
          datasets: [{ data: [status.present || 0, status.late || 0, status.absent || 0, status.rejected || 0], backgroundColor: ['#35d39a', '#32c5df', '#f2b85b', '#f07178'], borderColor: '#101f31', borderWidth: 4, hoverOffset: 5 }]
        },
        options: { responsive: true, maintainAspectRatio: false, cutout: '72%', plugins: { legend: { display: false }, tooltip: { backgroundColor: '#101f31', padding: 12 } } }
      });
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => window.setTimeout(renderCharts, 0), { once: true });
  } else {
    window.setTimeout(renderCharts, 0);
  }
})();
