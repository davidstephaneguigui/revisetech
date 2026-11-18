import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import ArenaHeader from './ArenaHeader';
import StudentHub from '../features/accueil/StudentHub';
import StudentChallenges, { ChallengeQuiz } from '../features/defis/StudentChallenges';
import StudentNotebook from '../features/classeur/StudentNotebook';
import ChapterDetail from '../features/classeur/ChapterDetail';
import ActivityPlayer from '../features/classeur/ActivityPlayer';

export default function ArenaApp() {
  const dataScript = document.getElementById('student-hub-data');
  const student = dataScript ? JSON.parse(dataScript.textContent) : {};

  return (
    <BrowserRouter basename="/eleve">
      {/* Le Header est là, visible sur toutes les pages */}
      <ArenaHeader student={student} />
      
      <Routes>
        <Route path="/" element={<StudentHub userData={student} />} />
        <Route path="/defis" element={<StudentChallenges />} />
        <Route path="/defis/quiz/:id" element={<ChallengeQuiz />} />
        <Route path="/classeur" element={<StudentNotebook />} />
        <Route path="/classeur/chapitre/:chapterId" element={<ChapterDetail />} />
        <Route path="/classeur/chapitre/:chapterId/activite/:activityId" element={<ActivityPlayer />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}